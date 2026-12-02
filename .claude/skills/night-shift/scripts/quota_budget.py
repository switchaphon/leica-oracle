#!/usr/bin/env python3
import argparse
import datetime
import json
import os
import re
import sys
import time

WINDOWS = ("five_hour", "seven_day")
MIN_GAP_S = 1200.0
MAX_GAP_S = 10800.0
SAME_WINDOW_TOLERANCE_S = 120.0
DEDUPE_S = 60.0
OVER_FACTOR = 1.1
UNDER_FACTOR = 0.7
FIVE_HOUR_HARD_PCT = 95.0
SEVEN_DAY_CAP_PCT = 99.5
STALE_S = 2700.0
MIN_HOURS_LEFT = 0.25
HHMM = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
SEVEN_DAY_S = 7 * 86400.0
FIVE_HOUR_S = 5 * 3600.0
ADOPT_PROJECTED_S = 86400.0
QUANTUM_PCT = 1.0
EXIT_OK, EXIT_USAGE, EXIT_OVER, EXIT_UNKNOWN = 0, 2, 10, 12


def state_dir_default():
    return os.environ.get("NIGHT_SHIFT_STATE_DIR") or os.path.expanduser("~/.claude/night-shift")


def runcat_state_path(key):
    return os.path.expanduser(f"~/.claude/.runcat-{key}.state.json")


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def read_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    out = {}
    for name in WINDOWS:
        win = data.get(name)
        if isinstance(win, dict) and is_number(win.get("value")) and is_number(win.get("resets_at")):
            out[name] = {"value": float(win["value"]), "resets_at": float(win["resets_at"])}
        else:
            out[name] = None
    return out


def window_budget(value, resets_at, now, unit_hours):
    hours_left = (resets_at - now) / 3600.0
    if hours_left <= 0:
        return None
    return (100.0 - value) / (hours_left / unit_hours)


def same_window(a, b):
    return abs(a - b) <= SAME_WINDOW_TOLERANCE_S


def baseline(history, window, current, now):
    best = None
    for item in history:
        win = item.get(window)
        if not isinstance(win, dict) or not is_number(item.get("ts")):
            continue
        age = now - item["ts"]
        if age < MIN_GAP_S or age > MAX_GAP_S:
            continue
        if not same_window(win.get("resets_at", 0), current["resets_at"]):
            continue
        if best is None or item["ts"] < best["ts"]:
            best = {"ts": item["ts"], "value": float(win["value"])}
    return best


def burn_rate(history, window, current, now):
    base = baseline(history, window, current, now)
    if base is None:
        return None
    return max(current["value"] - base["value"], 0.0) / ((now - base["ts"]) / 3600.0)


def next_local_time(now, hhmm):
    hour, minute = (int(part) for part in hhmm.split(":"))
    base = datetime.datetime.fromtimestamp(now)
    target = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target.timestamp() <= now:
        target = target + datetime.timedelta(days=1)
    return target.timestamp()


def roll_seven_day(win, now):
    if win["resets_at"] > now:
        return win, None
    periods = int((now - win["resets_at"]) // SEVEN_DAY_S) + 1
    rolled_at = win["resets_at"] + (periods - 1) * SEVEN_DAY_S
    return {"value": 0.0, "resets_at": win["resets_at"] + periods * SEVEN_DAY_S}, rolled_at


def start_shift(state, now, until_hhmm, share):
    seven = (state or {}).get("seven_day")
    if not seven:
        raise ValueError("no 7d window in the quota state")
    window, rolled_at = roll_seven_day(seven, now)
    b7 = window_budget(window["value"], window["resets_at"], now, 24.0)
    return {
        "start_ts": now,
        "end_ts": next_local_time(now, until_hhmm),
        "share": share,
        "u7_start": window["value"],
        "resets7_at": window["resets_at"],
        "b7_start": b7,
        "allowance": min(share * b7, 100.0 - window["value"]),
        "projected": rolled_at is not None,
    }


def pace(base, current, now, allowed):
    if base is None:
        return "UNKNOWN"
    gap_h = (now - base["ts"]) / 3600.0
    delta = max(current["value"] - base["value"], 0.0)
    low = max(delta - QUANTUM_PCT, 0.0) / gap_h
    high = (delta + QUANTUM_PCT) / gap_h
    if low > OVER_FACTOR * allowed:
        return "OVER"
    if high < UNDER_FACTOR * allowed:
        return "UNDER"
    return "ON"


def evaluate_five_hour(win, history, now, reasons):
    if win["resets_at"] <= now:
        reasons.append(f"5h window rolled over at {fmt_time(win['resets_at'])}; usage taken as 0% until a session on this key refreshes it")
        win = {"value": 0.0, "resets_at": now + FIVE_HOUR_S}
    budget = window_budget(win["value"], win["resets_at"], now, 1.0)
    base = baseline(history, "five_hour", win, now)
    burn = burn_rate(history, "five_hour", win, now)
    cause = None
    if win["value"] >= FIVE_HOUR_HARD_PCT:
        verdict = "OVER"
        reasons.append(f"5h at {win['value']:.0f}%")
    else:
        verdict = pace(base, win, now, budget)
        if base is None:
            cause = "history"
            reasons.append("no 5h burn history yet")
    return {
        "used": win["value"],
        "hours_left": (win["resets_at"] - now) / 3600.0,
        "resets_at": win["resets_at"],
        "budget_per_hour": budget,
        "burn_per_hour": burn,
        "verdict": verdict,
        "unknown_cause": cause,
    }


def live_shift(shift, now, reasons):
    if not shift:
        return None
    if now >= shift["end_ts"]:
        reasons.append("shift ended, its file is ignored")
        return None
    return shift


def unknown_seven_day(win, now, cause):
    return {"used": win["value"], "days_left": max((win["resets_at"] - now) / 86400.0, 0.0), "resets_at": win["resets_at"],
            "budget_per_day": None, "burn_per_hour": None, "allowed_per_hour": None, "allowance": None,
            "spent": None, "verdict": "UNKNOWN", "unknown_cause": cause}


def evaluate_seven_day(win, history, shift, now, reasons):
    win, rolled_at = roll_seven_day(win, now)
    if rolled_at is not None:
        reasons.append(f"7d window rolled over at {fmt_time(rolled_at)}; usage taken as 0% until a session on this key refreshes it")
    budget = window_budget(win["value"], win["resets_at"], now, 24.0)
    base = baseline(history, "seven_day", win, now)
    burn = burn_rate(history, "seven_day", win, now)
    allowance = spent = None
    verdict = cause = None
    if shift:
        hours_left = max((shift["end_ts"] - now) / 3600.0, MIN_HOURS_LEFT)
        shift_hours = max((shift["end_ts"] - shift["start_ts"]) / 3600.0, MIN_HOURS_LEFT)
        u7_start = shift["u7_start"]
        allowance = shift["allowance"]
        rebased = not same_window(shift["resets7_at"], win["resets_at"])
        if rebased and shift.get("projected") and abs(shift["resets7_at"] - win["resets_at"]) < ADOPT_PROJECTED_S:
            rebased = False
        if rebased and shift["resets7_at"] > now + SAME_WINDOW_TOLERANCE_S:
            reasons.append("7d reset time changed before the shift's window ended: another account may be writing this key")
            return {**unknown_seven_day(win, now, "account"), "budget_per_day": budget, "burn_per_hour": burn}
        if rebased:
            reset_ts = shift["resets7_at"]
            fraction = min(max((shift["end_ts"] - reset_ts) / 3600.0 / shift_hours, 0.0), 1.0)
            u7_start = 0.0
            allowance = shift["share"] * (100.0 / 7.0) * fraction
            reasons.append("7d reset during the shift, the night allowance was rebased")
        spent = max(win["value"] - u7_start, 0.0)
        allowed = max(allowance - spent, 0.0) / hours_left
        line = allowance * min(max((now - shift["start_ts"]) / 3600.0 / shift_hours, 0.0), 1.0)
        if spent >= allowance:
            verdict = "OVER"
            reasons.append(f"night allowance spent ({spent:.1f}% of {allowance:.1f}%)")
        elif not rebased and spent > line + QUANTUM_PCT:
            verdict = "OVER"
            reasons.append(f"ahead of the pace line ({spent:.1f}% spent, line {line:.1f}%)")
    else:
        allowed = budget / 24.0
    if verdict is None and win["value"] >= SEVEN_DAY_CAP_PCT:
        verdict = "OVER"
        reasons.append("7d cap reached")
    if verdict is None:
        verdict = pace(base, win, now, allowed)
        if base is None:
            cause = "history"
            reasons.append("no 7d burn history yet")
    return {
        "used": win["value"],
        "days_left": (win["resets_at"] - now) / 86400.0,
        "resets_at": win["resets_at"],
        "budget_per_day": budget,
        "burn_per_hour": burn,
        "allowed_per_hour": allowed,
        "allowance": allowance,
        "spent": spent,
        "verdict": verdict,
        "unknown_cause": cause,
    }


def combine(verdicts):
    if "OVER" in verdicts:
        return "OVER"
    if "UNKNOWN" in verdicts:
        return "UNKNOWN"
    if verdicts and all(v == "UNDER" for v in verdicts):
        return "UNDER"
    return "ON"


def first_batch_allowed(verdict, parts):
    if verdict in ("UNDER", "ON"):
        return True
    if verdict != "UNKNOWN":
        return False
    unknown = [p for p in parts if p and p.get("verdict") == "UNKNOWN"]
    return bool(unknown) and all(p.get("unknown_cause") == "history" for p in unknown)


def evaluate(state, history, shift, now, state_age_s=None):
    reasons = []
    if state is None:
        return {"verdict": "UNKNOWN", "reasons": ["quota state unreadable"], "five_hour": None, "seven_day": None,
                "first_batch_ok": False, "shift_hours_left": None}
    if state_age_s is not None and state_age_s > STALE_S:
        reasons.append(f"quota state is {int(state_age_s // 60)} min old")
    verdicts = []
    five_out = None
    if state.get("five_hour"):
        five_out = evaluate_five_hour(state["five_hour"], history, now, reasons)
        verdicts.append(five_out["verdict"])
    seven_out = None
    active_shift = live_shift(shift, now, reasons)
    if state.get("seven_day"):
        seven_out = evaluate_seven_day(state["seven_day"], history, active_shift, now, reasons)
        verdicts.append(seven_out["verdict"])
    else:
        reasons.append("no 7d data in the quota state")
        verdicts.append("UNKNOWN")
    verdict = combine(verdicts)
    return {
        "verdict": verdict,
        "reasons": reasons,
        "five_hour": five_out,
        "seven_day": seven_out,
        "first_batch_ok": first_batch_allowed(verdict, [five_out, seven_out]) if state.get("seven_day") else False,
        "shift_hours_left": (active_shift["end_ts"] - now) / 3600.0 if active_shift else None,
    }


def read_history(path):
    items = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    items.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return items


def append_reading(path, state, now, history):
    entry = {"ts": now, "five_hour": state.get("five_hour"), "seven_day": state.get("seven_day")}
    if history:
        last = history[-1]
        if now - last.get("ts", 0) < DEDUPE_S and last.get("five_hour") == entry["five_hour"] and last.get("seven_day") == entry["seven_day"]:
            return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def paths_for(key, state_dir):
    return os.path.join(state_dir, f"quota-{key}.jsonl"), os.path.join(state_dir, f"shift-{key}.json")


def runcat_display_path(key):
    return os.path.expanduser(f"~/.claude/runcat-{key}.json")


def freshest_age(paths, now):
    mtimes = []
    for path in paths:
        try:
            mtimes.append(os.path.getmtime(path))
        except (OSError, TypeError):
            continue
    return now - max(mtimes) if mtimes else None


def check(key, now, state_dir, state_file=None, record=True, display_file=None):
    path = state_file or runcat_state_path(key)
    if display_file is None and state_file is None:
        display_file = runcat_display_path(key)
    state = read_state(path)
    age = freshest_age([path, display_file], now)
    history_path, shift_path = paths_for(key, state_dir)
    history = read_history(history_path)
    shift = read_json(shift_path)
    result = evaluate(state, history, shift, now, age)
    if record and state:
        append_reading(history_path, state, now, history)
    result["key"] = key
    result["now"] = now
    result["state_age_s"] = age
    return result


def fmt_time(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%a %d %b %H:%M")


def fmt_num(x, digits=2):
    return "-" if x is None else f"{x:.{digits}f}"


def render(result):
    lines = [f"quota {result.get('key')} · {datetime.datetime.fromtimestamp(result['now']).strftime('%Y-%m-%d %H:%M')}"]
    s = result.get("seven_day")
    if s and s.get("budget_per_day") is not None:
        lines.append(f"7d: ใช้ไป {s['used']:.0f}% · เหลือ {s['days_left']:.2f} วันถึง reset {fmt_time(s['resets_at'])} -> งบ {s['budget_per_day']:.1f}%/วัน")
        if s.get("allowance") is not None:
            lines.append(f"    คืนนี้ได้ {s['allowance']:.1f}% · ใช้ไป {s['spent']:.1f}% -> ใช้ได้ {fmt_num(s['allowed_per_hour'])}%/ชม. · ใช้จริง {fmt_num(s['burn_per_hour'])}%/ชม. -> {s['verdict']}")
        else:
            lines.append(f"    เทียบรายชั่วโมง {fmt_num(s['allowed_per_hour'])}%/ชม. · ใช้จริง {fmt_num(s['burn_per_hour'])}%/ชม. -> {s['verdict']}")
    elif s:
        lines.append(f"7d: {s['verdict']}")
    f = result.get("five_hour")
    if f and f.get("budget_per_hour") is not None:
        lines.append(f"5h: ใช้ไป {f['used']:.0f}% · เหลือ {f['hours_left']:.1f} ชม.ถึง reset {fmt_time(f['resets_at'])} -> งบ {f['budget_per_hour']:.1f}%/ชม. · ใช้จริง {fmt_num(f['burn_per_hour'])}%/ชม. -> {f['verdict']}")
    elif f:
        lines.append(f"5h: {f['verdict']}")
    else:
        lines.append("5h: ไม่มีรอบ 5 ชม.")
    lines.append(f"verdict: {result['verdict']}")
    lines.extend(f"- {r}" for r in result.get("reasons", []))
    return "\n".join(lines)


def exit_code(verdict):
    return {"OVER": EXIT_OVER, "UNKNOWN": EXIT_UNKNOWN}.get(verdict, EXIT_OK)


def build_parser():
    p = argparse.ArgumentParser(
        prog="quota_budget.py",
        description="Pace a Claude token by Un's two budgets: hourly = (100 - used 5h) / hours to the 5h reset, "
                    "daily = (100 - used 7d) / days to the 7d reset. Reads ~/.claude/.runcat-<key>.state.json, keeps "
                    "its own reading history, and with a shift file compares the night's spend with one day's budget. "
                    "Exit 0 UNDER or ON, 10 OVER, 12 UNKNOWN.",
    )
    p.add_argument("--key", default=os.environ.get("CLAUDE_TOKEN_NAME"), help="token key, default $CLAUDE_TOKEN_NAME")
    p.add_argument("--state-file", help="quota state file, default ~/.claude/.runcat-<key>.state.json")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--start", action="store_true", help="start a night shift: record the allowance (needs --until)")
    p.add_argument("--until", help="shift end, local HH:MM")
    p.add_argument("--share", type=float, default=1.0, help="share of one day's budget the night may spend, default 1.0")
    p.add_argument("--end", action="store_true", help="end the shift: keep its file as shift-<key>.<date>.json")
    p.add_argument("--restart", action="store_true", help="with --start: replace a shift that has not ended (resets tonight's allowance)")
    return p


def end_shift(key, state_dir):
    _, shift_path = paths_for(key, state_dir)
    shift = read_json(shift_path)
    if not shift:
        return None
    day = datetime.datetime.fromtimestamp(shift.get("start_ts", time.time())).strftime("%Y-%m-%d")
    target = os.path.join(state_dir, f"shift-{key}.{day}.json")
    os.replace(shift_path, target)
    return target


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not args.key:
        print("no token key: pass --key or set CLAUDE_TOKEN_NAME", file=sys.stderr)
        return EXIT_USAGE
    state_dir = state_dir_default()
    now = time.time()
    if args.end:
        target = end_shift(args.key, state_dir)
        print(f"shift kept as {target}" if target else "no shift file")
        return EXIT_OK
    if args.start:
        if not args.until or not HHMM.match(args.until):
            print("--start needs --until HH:MM (24-hour local time, e.g. 07:30)", file=sys.stderr)
            return EXIT_USAGE
        _, shift_path = paths_for(args.key, state_dir)
        existing = read_json(shift_path)
        if existing and now < existing.get("end_ts", 0) and not args.restart:
            print(f"refused: a shift for {args.key} runs until {fmt_time(existing['end_ts'])}; this night already started "
                  f"(go to Tick). --restart replaces it and resets tonight's allowance.", file=sys.stderr)
            return EXIT_USAGE
        state = read_state(args.state_file or runcat_state_path(args.key))
        try:
            shift = start_shift(state, now, args.until, args.share)
        except ValueError as err:
            print(f"UNKNOWN: {err}")
            return EXIT_UNKNOWN
        os.makedirs(state_dir, exist_ok=True)
        with open(shift_path, "w", encoding="utf-8") as fh:
            json.dump(shift, fh)
        print(f"shift {args.key}: งบวันนี้ {shift['b7_start']:.2f}%/วัน x share {shift['share']:g} = คืนนี้ได้ {shift['allowance']:.2f}% ถึง {fmt_time(shift['end_ts'])}")
        result = check(args.key, now, state_dir, args.state_file)
        print(json.dumps(result, ensure_ascii=False) if args.json else render(result))
        if result["first_batch_ok"]:
            print("first batch: allowed")
            return EXIT_OK
        print("first batch: not allowed")
        return exit_code(result["verdict"]) or EXIT_UNKNOWN
    result = check(args.key, now, state_dir, args.state_file)
    print(json.dumps(result, ensure_ascii=False) if args.json else render(result))
    return exit_code(result["verdict"])


if __name__ == "__main__":
    sys.exit(main())
