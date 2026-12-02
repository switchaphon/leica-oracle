#!/usr/bin/env python3
import argparse
import json
import sys
from collections import deque

DEFAULT_DONE = {"Done", "Closed", "Resolved", "Cancelled", "Won't Do"}
DEFAULT_TODO = {"To Do", "Backlog", "Open", "Selected for Development"}
CATEGORY_STATE = {"done": "done", "new": "todo", "indeterminate": "doing"}


def unwrap(data):
    if isinstance(data, list) and data and isinstance(data[0], dict) and "text" in data[0]:
        return unwrap(json.loads(data[0]["text"]))
    if isinstance(data, dict) and isinstance(data.get("issues"), list):
        return data["issues"]
    if isinstance(data, list):
        return data
    return []


def load_issues(paths):
    seen = set()
    issues = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            for item in unwrap(json.load(fh)):
                key = item.get("key") if isinstance(item, dict) else None
                if key and key not in seen:
                    seen.add(key)
                    issues.append(item)
    return issues


def status_name(raw):
    if isinstance(raw, dict):
        return raw.get("name")
    return raw


def link_category(other):
    status = ((other or {}).get("fields") or {}).get("status") or {}
    return (status.get("statusCategory") or {}).get("key")


def blocks_links(issue):
    for link in issue.get("issuelinks") or []:
        if ((link.get("type") or {}).get("name")) != "Blocks":
            continue
        if link.get("inwardIssue"):
            yield "blocked_by", link["inwardIssue"]
        elif link.get("outwardIssue"):
            yield "blocks", link["outwardIssue"]


def build_graph(issues, done_names, todo_names):
    category = {}
    edges = {}
    for issue in issues:
        for direction, other in blocks_links(issue):
            key = other.get("key")
            if not key:
                continue
            cat = link_category(other)
            if cat and key not in category:
                category[key] = cat
            if direction == "blocked_by":
                edges.setdefault(key, set()).add(issue["key"])
            else:
                edges.setdefault(issue["key"], set()).add(key)
    state = {}
    for issue in issues:
        name = status_name(issue.get("status"))
        if name in done_names:
            state[issue["key"]] = "done"
        elif name in todo_names:
            state[issue["key"]] = "todo"
        else:
            state[issue["key"]] = CATEGORY_STATE.get(category.get(issue["key"]), "doing")
    for key, cat in category.items():
        state.setdefault(key, CATEGORY_STATE.get(cat, "unknown"))
    blocked_by = {}
    for src, dsts in edges.items():
        for dst in dsts:
            blocked_by.setdefault(dst, set()).add(src)
    return state, edges, blocked_by


def reach(start, edges, state):
    seen = {start}
    queue = deque([start])
    count = 0
    while queue:
        for nxt in edges.get(queue.popleft(), ()):
            if nxt in seen:
                continue
            seen.add(nxt)
            queue.append(nxt)
            if state.get(nxt) != "done":
                count += 1
    return count


def order(issues, busy, done_names=DEFAULT_DONE, todo_names=DEFAULT_TODO):
    state, edges, blocked_by = build_graph(issues, done_names, todo_names)
    startable, waiting, doing, busy_out = [], [], [], []
    for index, issue in enumerate(issues):
        key = issue["key"]
        summary = issue.get("summary", "")
        if key in busy:
            busy_out.append(key)
            continue
        if state[key] == "doing":
            doing.append({"key": key, "summary": summary, "status": status_name(issue.get("status"))})
            continue
        if state[key] != "todo":
            continue
        open_blockers = sorted(b for b in blocked_by.get(key, ()) if state.get(b) != "done")
        if open_blockers:
            waiting.append({"key": key, "summary": summary, "open_blockers": open_blockers})
            continue
        direct = sum(1 for d in edges.get(key, ()) if state.get(d) != "done")
        startable.append({"key": key, "summary": summary, "blocks_total": reach(key, edges, state),
                          "blocks_direct": direct, "index": index})
    startable.sort(key=lambda e: (-e["blocks_total"], -e["blocks_direct"], e["index"]))
    for entry in startable:
        entry.pop("index")
    return {"startable": startable, "waiting": waiting, "doing": doing, "busy": busy_out}


def render(out):
    lines = [f"startable ({len(out['startable'])}):"]
    for n, e in enumerate(out["startable"], 1):
        lines.append(f"  {n:>2}. {e['key']:<10} blocks {e['blocks_total']} (direct {e['blocks_direct']})  {e['summary'][:80]}")
    lines.append(f"waiting ({len(out['waiting'])}):")
    for e in out["waiting"]:
        lines.append(f"  {e['key']:<10} <- {', '.join(e['open_blockers'])}")
    lines.append(f"doing, not in a window ({len(out['doing'])}):")
    for e in out["doing"]:
        lines.append(f"  {e['key']:<10} {e['status']}  {e['summary'][:70]}")
    lines.append(f"in a window ({len(out['busy'])}): {', '.join(out['busy']) or '-'}")
    return "\n".join(lines)


def split_csv(text):
    return {part.strip() for part in (text or "").split(",") if part.strip()}


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="queue_order.py",
        description="Order a sprint's tickets for the night shift. Reads Jira search results (the jira_search_issues "
                    "MCP output, raw or wrapped, or {issues: [...]}) with issuelinks. A ticket can start when it is To Do, "
                    "not in a window, and every 'is blocked by' ticket is done. Startable tickets are ranked by how many "
                    "open tickets they block (transitively, then directly, then Jira order). An unknown blocker status "
                    "counts as open.",
    )
    p.add_argument("files", nargs="+", help="search result files")
    p.add_argument("--busy", default="", help="comma list of keys already in a window")
    p.add_argument("--done-status", default=",".join(sorted(DEFAULT_DONE)), help="comma list of done status names")
    p.add_argument("--todo-status", default=",".join(sorted(DEFAULT_TODO)), help="comma list of to-do status names")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    out = order(load_issues(args.files), split_csv(args.busy), split_csv(args.done_status), split_csv(args.todo_status))
    print(json.dumps(out, ensure_ascii=False) if args.json else render(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
