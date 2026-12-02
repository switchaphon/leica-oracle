#!/usr/bin/env python3
import argparse
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import quota_budget

ACTIVE_STATES = {"working"}
PARKED_STATES = {"ready", "blocked", "paused"}
SETTABLE_STATES = {"working", "ready", "blocked", "paused", "none"}
TMUX_FORMAT = "#{window_id}\t#{window_index}\t#{window_name}\t#{window_panes}\t#{@ns_state}\t#{@ns_blocks}"
PAUSE_RATIO = 1.5
END_HOLD_HOURS = 0.75
STATUS_MAX_AGE_S = 3600.0
MARKER = re.compile(r"^(?:[⏺●•*-]\s*)?((?:READY|BLOCKED)\s+\S.*|(?:รอ PM|รอ Un):\s*\S.*)$")
QUIET_IDLE_S = 1800.0
SESSIONS_DIR = os.path.expanduser("~/.claude/sessions")
PROJECTS_DIR = os.path.expanduser("~/.claude/projects")


def parse_tmux_windows(text):
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 4 or not parts[0].strip():
            continue
        state = parts[4].strip() if len(parts) > 4 and parts[4].strip() else None
        blocks = int(parts[5]) if len(parts) > 5 and parts[5].strip().isdigit() else None
        rows.append({"id": parts[0], "index": int(parts[1]), "name": parts[2], "panes": int(parts[3]), "state": state,
                     "blocks": blocks})
    return rows


def send_refusal(row):
    if row.get("panes") != 1:
        return f"'{row.get('name')}' has {row.get('panes')} panes; type into its Claude pane yourself"
    if row.get("claude") and row.get("busy") != "idle":
        return f"Claude in '{row.get('name')}' is {row.get('busy') or 'not idle'}; try at the next tick"
    return None


def send_text(window_id, text):
    for cmd in (["tmux", "send-keys", "-t", window_id, "-l", text], ["tmux", "send-keys", "-t", window_id, "Enter"]):
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "tmux send-keys failed")
        time.sleep(0.5)


def screen_markers(text, lines=12):
    rows = [line.rstrip() for line in text.split("\n")]
    cut = len(rows)
    for k in range(len(rows) - 1, -1, -1):
        if rows[k].lstrip().startswith("❯"):
            cut = k
            while cut > 0 and rows[cut - 1].strip() and set(rows[cut - 1].strip()) <= {"─"}:
                cut -= 1
            break
    above = [r for r in rows[:cut] if r.strip()][-lines:]
    found = []
    for r in above:
        match = MARKER.match(r.strip())
        if match:
            found.append(match.group(1).strip())
    return found


def capture_screen(target):
    proc = subprocess.run(["tmux", "capture-pane", "-p", "-J", "-t", target], capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else ""


def read_screens(rows):
    screens = {}
    for r in rows:
        if not r.get("state") or not r.get("claude") or r.get("busy") != "idle":
            continue
        markers = screen_markers(capture_screen(r.get("pane") or r["id"]))
        if markers or (r.get("state") == "working" and (r.get("idle_s") or 0) >= QUIET_IDLE_S):
            screens[r["name"]] = markers
    return screens


def find_by_session(rows, session_id):
    return [(r["id"], r["name"]) for r in rows if session_id and r.get("session_id") == session_id]


def resolve_window(rows, name):
    matches = [r["id"] for r in rows if r["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"'{name}' matches {len(matches)} windows")
    return matches[0]


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def load_registry(sessions_dir, tmux_session, is_alive):
    prefix = tmux_session + ":"
    out = {}
    for path in glob.glob(os.path.join(sessions_dir, "*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            continue
        tmux = entry.get("tmux") or ""
        pid = entry.get("pid")
        if not tmux.startswith(prefix) or not isinstance(pid, int) or not is_alive(pid):
            continue
        window_id = tmux[len(prefix):].split(".")[0]
        previous = out.get(window_id)
        if previous is None or entry.get("startedAt", 0) > previous.get("startedAt", 0):
            out[window_id] = entry
    return out


def dead_sessions(sessions_dir, tmux_session, is_alive):
    prefix = tmux_session + ":"
    out = {}
    for path in glob.glob(os.path.join(sessions_dir, "*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            continue
        tmux = entry.get("tmux") or ""
        pid = entry.get("pid")
        if not tmux.startswith(prefix) or not isinstance(pid, int) or is_alive(pid):
            continue
        window_id = tmux[len(prefix):].split(".")[0]
        previous = out.get(window_id)
        if previous is None or entry.get("startedAt", 0) > previous.get("startedAt", 0):
            out[window_id] = entry
    return out


def pane_session(sessions_dir, pane_id, is_alive):
    best = None
    for path in glob.glob(os.path.join(sessions_dir, "*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            continue
        tmux = entry.get("tmux") or ""
        pid = entry.get("pid")
        if not tmux.endswith("." + pane_id) or not isinstance(pid, int) or not is_alive(pid):
            continue
        if best is None or entry.get("startedAt", 0) > best.get("startedAt", 0):
            best = entry
    return best


def find_transcript(projects_dir, session_id):
    matches = glob.glob(os.path.join(projects_dir, "*", f"{session_id}.jsonl"))
    return matches[0] if matches else None


def last_context(lines):
    seen = False
    found = None
    for raw in lines:
        if b'"usage"' not in raw and b"compact_boundary" not in raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if rec.get("isSidechain"):
            continue
        if rec.get("subtype") == "compact_boundary":
            post = (rec.get("compactMetadata") or {}).get("postTokens")
            seen, found = True, int(post) if isinstance(post, (int, float)) else None
            continue
        msg = rec.get("message")
        if not isinstance(msg, dict) or msg.get("role") != "assistant" or not isinstance(msg.get("usage"), dict):
            continue
        if rec.get("isApiErrorMessage") or msg.get("model") == "<synthetic>":
            continue
        usage = msg["usage"]
        seen = True
        found = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return seen, found


def context_tokens(path, tail_bytes=4_000_000):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            if size > tail_bytes:
                fh.seek(size - tail_bytes)
                seen, found = last_context(fh.read().split(b"\n")[1:])
                if seen:
                    return found
                fh.seek(0)
            return last_context(fh.read().split(b"\n"))[1]
    except OSError:
        return None


def machine_status(load5, cpus, mem_free_pct, load_factor=3.0, min_free_pct=20):
    reasons = []
    if load5 > load_factor * cpus:
        reasons.append(f"load5 {load5:.1f} > {load_factor * cpus:.0f}")
    if mem_free_pct is not None and mem_free_pct < min_free_pct:
        reasons.append(f"free memory {mem_free_pct}% < {min_free_pct}%")
    return {"load5": load5, "cpus": cpus, "mem_free_pct": mem_free_pct, "ok": not reasons, "reason": "; ".join(reasons) or None}


def count_left_working(previous, rows):
    still = {r["name"] for r in rows if r.get("state") in ACTIVE_STATES or r.get("state") == "paused"}
    return len(set(previous) - still)


def load_previous_working(path, now, max_age_s=STATUS_MAX_AGE_S):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or now - float(data.get("ts", 0)) > max_age_s:
        return []
    return list(data.get("working") or [])


def plan_actions(rows, quota_verdict, machine_ok, max_active, batch, compact_at, left_working, queue_left=None,
                 burn_ratio=None, shift_hours_left=None, quota_stale=False):
    active = [r for r in rows if r.get("state") in ACTIVE_STATES]
    parked = [r for r in rows if r.get("state") in PARKED_STATES]
    compact_now, compact_later = [], []
    for r in active:
        if r.get("ctx") is not None and r["ctx"] >= compact_at:
            if r.get("busy") == "idle" and r.get("panes") == 1:
                compact_now.append(r["name"])
            else:
                compact_later.append(r["name"])
    no_claude = [r["name"] for r in rows if r.get("state") and not r.get("claude")]
    room = max(max_active - len(active), 0)
    near_end = shift_hours_left is not None and shift_hours_left < END_HOLD_HOURS
    pause = None
    if quota_verdict == "OVER" and burn_ratio is not None and burn_ratio >= PAUSE_RATIO and active:
        pause = min(active, key=lambda r: (r.get("blocks") or 0, -(r.get("index") or 0)))["name"]
    resume = []
    if quota_verdict == "UNDER" and machine_ok and not near_end:
        paused = sorted((r for r in rows if r.get("state") == "paused"), key=lambda r: (-(r.get("blocks") or 0), r.get("index") or 0))
        resume = [r["name"] for r in paused[:min(batch, room)]]
    hold = None
    if not machine_ok:
        spawn, hold = 0, "machine busy"
    elif quota_stale and active:
        spawn, hold = 0, "quota state not refreshed for 45+ min while windows work: are the new windows on this token?"
    elif near_end:
        spawn, hold = 0, "less than 45 min left in the shift"
    elif quota_verdict in ("OVER", "UNKNOWN"):
        spawn, hold = 0, f"quota {quota_verdict}"
    elif quota_verdict == "UNDER":
        spawn = max(min(batch, room) - len(resume), 0)
    else:
        spawn = min(batch, room, left_working)
        if spawn == 0:
            hold = "quota ON: open only to replace windows that left working"
    if queue_left is not None and spawn:
        if queue_left <= 0:
            spawn, hold = 0, "queue empty"
        else:
            spawn = min(spawn, queue_left)
    if queue_left is not None and queue_left <= 0 and hold is None:
        hold = "queue empty"
    if spawn == 0 and hold is None and room == 0:
        hold = "max active reached"
    return {"active": len(active), "parked": len(parked), "compact_now": compact_now, "compact_later": compact_later,
            "no_claude": no_claude, "spawn": spawn, "hold_reason": hold, "pause": pause, "resume": resume}


def memory_free_pct():
    if not shutil.which("memory_pressure"):
        return None
    try:
        out = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"free percentage:\s*(\d+)%", out)
    return int(match.group(1)) if match else None


def current_tmux_session():
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return None
    out = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#S"], capture_output=True, text=True)
    return out.stdout.strip() or None


def status_path(state_dir, session):
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", session)
    return os.path.join(state_dir, f"status-{safe}.json")


def fmt_tokens(n):
    return "-" if n is None else f"{n / 1000:.0f}K"


def fmt_idle(seconds):
    if seconds is None:
        return ""
    if seconds < 3600:
        return f" {int(seconds // 60)}m"
    return f" {seconds / 3600:.1f}h"


def tmux_windows(session):
    proc = subprocess.run(["tmux", "list-windows", "-t", session, "-F", TMUX_FORMAT], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"tmux list-windows -t {session} failed")
    return parse_tmux_windows(proc.stdout)


def gather_rows(session, now):
    windows = tmux_windows(session)
    registry = load_registry(SESSIONS_DIR, session, pid_alive)
    dead = dead_sessions(SESSIONS_DIR, session, pid_alive)
    rows = []
    for w in windows:
        entry = registry.get(w["id"])
        busy = idle_s = ctx = session_id = None
        if entry:
            session_id = entry.get("sessionId")
            busy = entry.get("status")
            updated = entry.get("statusUpdatedAt")
            if busy == "idle" and isinstance(updated, (int, float)):
                idle_s = max(now - updated / 1000.0, 0.0)
            transcript = find_transcript(PROJECTS_DIR, session_id) if session_id else None
            ctx = context_tokens(transcript) if transcript else None
        dead_id = None if entry else (dead.get(w["id"]) or {}).get("sessionId")
        pane = (entry.get("tmux") or "").rpartition(".")[2] if entry else None
        rows.append({**w, "claude": entry is not None, "busy": busy, "idle_s": idle_s, "ctx": ctx,
                     "session_id": session_id, "dead_session_id": dead_id, "pane": pane or None})
    return rows


def set_window_option(session, assignment, option, allowed=None):
    name, sep, value = assignment.rpartition("=")
    if not sep or not name:
        raise ValueError(f"expected NAME=VALUE, got '{assignment}'")
    if allowed is not None and value not in allowed:
        raise ValueError(f"value must be one of {', '.join(sorted(allowed))}")
    window_id = resolve_window(tmux_windows(session), name)
    if value == "none":
        cmd = ["tmux", "set-option", "-wu", "-t", window_id, option]
    else:
        cmd = ["tmux", "set-option", "-w", "-t", window_id, option, value]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "tmux set-option failed")
    return window_id, name, value


def render_screens(session, rows, screens):
    if not screens:
        return ["screens: no idle managed window shows a marker"]
    lines = ["screens (idle managed windows, read-only):"]
    for name, markers in screens.items():
        row = next(r for r in rows if r["name"] == name)
        if markers:
            lines.extend(f"- {name}: {m}" for m in markers)
        else:
            lines.append(f"- {name}: idle{fmt_idle(row.get('idle_s'))} with no marker -> maw peek {session}:{row['index']} --lines 40")
    return lines


def render(session, now, rows, plan, machine, quota, max_active, compact_at):
    stamp = datetime.datetime.fromtimestamp(now).strftime("%H:%M")
    mem = "-" if machine["mem_free_pct"] is None else f"{machine['mem_free_pct']}%"
    health = "ok" if machine["ok"] else f"BUSY ({machine['reason']})"
    lines = [f"{session} · {stamp} · active {plan['active']}/{max_active} · parked {plan['parked']} · "
             f"machine {health} (load5 {machine['load5']:.1f}/{3 * machine['cpus']}, free mem {mem})"]
    if quota:
        s = quota.get("seven_day") or {}
        detail = ""
        if s.get("allowed_per_hour") is not None:
            detail = f" (7d burn {quota_budget.fmt_num(s.get('burn_per_hour'))}%/h, allowed {quota_budget.fmt_num(s.get('allowed_per_hour'))}%/h)"
        lines.append(f"quota {quota.get('key')}: {quota['verdict']}{detail}" + "".join(f" · {r}" for r in quota.get("reasons", [])))
    else:
        lines.append("quota: no key (pass --key or set CLAUDE_TOKEN_NAME)")
    lines.append(f"{'idx':>4}  {'window':<22} {'state':<8} {'claude':<10} {'ctx':>6}  panes")
    for r in rows:
        claude = (r["busy"] or "?") + fmt_idle(r["idle_s"]) if r["claude"] else "-"
        flag = ""
        if r["name"] in plan["compact_now"]:
            flag = "  COMPACT now"
        elif r["name"] in plan["compact_later"]:
            flag = "  COMPACT at next idle"
        elif r["name"] in plan["no_claude"]:
            flag = "  NO CLAUDE" + (f" (last session {r['dead_session_id']})" if r.get("dead_session_id") else "")
        blocks = "" if r.get("blocks") is None else f"  blocks {r['blocks']}"
        lines.append(f"{r['index']:>4}  {r['name'][:22]:<22} {(r['state'] or '-'):<8} {claude:<10} {fmt_tokens(r['ctx']):>6}  {r['panes']}{blocks}{flag}")
    lines.append("due:")
    if plan["compact_now"]:
        lines.append(f"- compact now (>= {fmt_tokens(compact_at)}, idle, one pane): {', '.join(plan['compact_now'])}")
    if plan["compact_later"]:
        lines.append(f"- compact at next idle: {', '.join(plan['compact_later'])}")
    if plan["no_claude"]:
        lines.append(f"- managed window without a live Claude: {', '.join(plan['no_claude'])}")
    if plan["pause"]:
        lines.append(f"- pause {plan['pause']} (7d burn >= {PAUSE_RATIO:g} x allowed; fewest blocked tickets, newest first)")
    if plan["resume"]:
        lines.append(f"- resume first: {', '.join(plan['resume'])}")
    lines.append(f"- open up to {plan['spawn']} new window(s)" if plan["spawn"] else f"- open none: {plan['hold_reason']}")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="shift_status.py",
        description="One status table per night-shift tick: every window of a tmux session with its @ns_state, Claude "
                    "busy/idle, context tokens (last main-chain assistant usage in its transcript) and panes; the active "
                    "count (@ns_state working only), machine load and free memory, the quota verdict, and what is due "
                    "(compact, open new windows, hold). Run once per tick: it records which windows were working so the "
                    "next run can count the ones that left (use --peek to re-check without recording).",
    )
    p.add_argument("--session", help="tmux session, default the session of $TMUX_PANE")
    p.add_argument("--key", default=os.environ.get("CLAUDE_TOKEN_NAME"), help="quota token key, default $CLAUDE_TOKEN_NAME")
    p.add_argument("--compact-at", type=int, default=750_000, help="context tokens that make a working window due for /compact")
    p.add_argument("--max-active", type=int, default=15, help="max windows in state working")
    p.add_argument("--batch", type=int, default=3, help="max new windows per tick")
    p.add_argument("--queue-left", type=int, help="startable tickets left in the queue")
    p.add_argument("--peek", action="store_true", help="do not record this run (no quota history, no working set)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--whoami", action="store_true", help="print the Claude session id, name and tmux target of the pane running this")
    p.add_argument("--resolve", metavar="NAME", help="print the window id (@N) of the one window with this exact name, exit 2 otherwise")
    p.add_argument("--set-state", metavar="NAME=STATE", help="set @ns_state of the one window with this exact name (working|ready|blocked|paused|none)")
    p.add_argument("--set-blocks", metavar="NAME=N", help="set @ns_blocks (open tickets this window's ticket blocks)")
    p.add_argument("--find-session", metavar="SESSION_ID", help="print '<window id> <name>' of the window running this Claude session, exit 2 if none")
    p.add_argument("--send", metavar="NAME=TEXT", help="type TEXT and Enter into the one window with this exact name; refuses a busy Claude or a split window")
    args = p.parse_args(argv)
    if args.whoami:
        pane = os.environ.get("TMUX_PANE")
        entry = pane_session(SESSIONS_DIR, pane, pid_alive) if pane else None
        if not entry:
            print("no live Claude session registered for this tmux pane", file=sys.stderr)
            return 2
        print(f"session {entry.get('sessionId')} · name {entry.get('name')} · tmux {entry.get('tmux')} · cwd {entry.get('cwd')}")
        return 0
    session = args.session or current_tmux_session()
    if not session:
        print("no tmux session: pass --session", file=sys.stderr)
        return 2
    try:
        if args.resolve:
            print(resolve_window(tmux_windows(session), args.resolve))
            return 0
        if args.set_state:
            window_id, name, value = set_window_option(session, args.set_state, "@ns_state", SETTABLE_STATES)
            print(f"{name} ({window_id}): @ns_state {value}")
            return 0
        if args.set_blocks:
            if not args.set_blocks.rpartition("=")[2].isdigit():
                raise ValueError("expected NAME=N with N a whole number")
            window_id, name, value = set_window_option(session, args.set_blocks, "@ns_blocks")
            print(f"{name} ({window_id}): @ns_blocks {value}")
            return 0
    except (ValueError, RuntimeError) as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    now = time.time()
    try:
        rows = gather_rows(session, now)
    except RuntimeError as err:
        print(err, file=sys.stderr)
        return 2
    if args.send:
        name, sep, text = args.send.partition("=")
        try:
            if not sep or not name or not text:
                raise ValueError(f"expected NAME=TEXT, got '{args.send}'")
            window_id = resolve_window(rows, name)
            row = next(r for r in rows if r["id"] == window_id)
            refusal = send_refusal(row)
            if refusal:
                raise ValueError(refusal)
            send_text(window_id, text)
        except (ValueError, RuntimeError) as err:
            print(f"refused: {err}", file=sys.stderr)
            return 2
        print(f"sent to {name} ({window_id}): {text}")
        return 0
    if args.find_session:
        found = find_by_session(rows, args.find_session)
        if len(found) != 1:
            print(f"refused: session {args.find_session} runs in {len(found)} windows of {session}", file=sys.stderr)
            return 2
        print(f"{found[0][0]} {found[0][1]}")
        return 0
    state_dir = quota_budget.state_dir_default()
    quota = quota_budget.check(args.key, now, state_dir, record=not args.peek) if args.key else None
    verdict = quota["verdict"] if quota else "UNKNOWN"
    seven = (quota or {}).get("seven_day") or {}
    burn, allowed = seven.get("burn_per_hour"), seven.get("allowed_per_hour")
    burn_ratio = burn / allowed if burn is not None and allowed else None
    machine = machine_status(os.getloadavg()[1], os.cpu_count() or 1, memory_free_pct())
    record_path = status_path(state_dir, session)
    left = count_left_working(load_previous_working(record_path, now), rows)
    age = (quota or {}).get("state_age_s")
    plan = plan_actions(rows, verdict, machine["ok"], args.max_active, args.batch, args.compact_at, left, args.queue_left,
                        burn_ratio, (quota or {}).get("shift_hours_left"), age is not None and age > quota_budget.STALE_S)
    if not args.peek:
        os.makedirs(state_dir, exist_ok=True)
        with open(record_path, "w", encoding="utf-8") as fh:
            json.dump({"ts": now, "working": [r["name"] for r in rows if r.get("state") in ACTIVE_STATES]}, fh)
    screens = read_screens(rows)
    if args.json:
        print(json.dumps({"session": session, "now": now, "rows": rows, "plan": plan, "machine": machine,
                          "quota": quota, "left_working": left, "screens": screens}, ensure_ascii=False))
    else:
        print(render(session, now, rows, plan, machine, quota, args.max_active, args.compact_at))
        print("\n".join(render_screens(session, rows, screens)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
