import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import queue_order as qo

BLOCKS = {"name": "Blocks", "inward": "is blocked by", "outward": "blocks"}


def linked(key, category, name):
    if category is None:
        return {"key": key}
    return {"key": key, "fields": {"status": {"name": name, "statusCategory": {"key": category}}}}


def blocked_by(key, category="new", name="To Do"):
    return {"type": BLOCKS, "inwardIssue": linked(key, category, name)}


def blocks(key, category="new", name="To Do"):
    return {"type": BLOCKS, "outwardIssue": linked(key, category, name)}


def relates(key):
    return {"type": {"name": "Relates", "inward": "relates to", "outward": "relates to"}, "outwardIssue": linked(key, "new", "To Do")}


def issue(key, status="To Do", links=()):
    return {"key": key, "summary": f"summary of {key}", "status": status, "issuelinks": list(links)}


def keys(entries):
    return [e["key"] for e in entries]


class OrderTest(unittest.TestCase):
    def test_inward_means_blocked_by(self):
        out = qo.order([issue("A", links=[blocked_by("X")])], set())
        self.assertEqual(keys(out["startable"]), [])
        self.assertEqual(out["waiting"][0]["key"], "A")
        self.assertEqual(out["waiting"][0]["open_blockers"], ["X"])

    def test_outward_means_blocks(self):
        out = qo.order([issue("A", links=[blocks("B")]), issue("B")], set())
        self.assertEqual(keys(out["startable"]), ["A"])
        self.assertEqual(out["startable"][0]["blocks_direct"], 1)
        self.assertEqual(out["startable"][0]["blocks_total"], 1)
        self.assertEqual(out["waiting"][0]["open_blockers"], ["A"])

    def test_rank_transitive_then_direct_then_input(self):
        issues = [
            issue("P"),
            issue("A", links=[blocks("B")]),
            issue("B", links=[blocks("C")]),
            issue("C"),
            issue("D", links=[blocks("E"), blocks("F")]),
            issue("E"),
            issue("F"),
            issue("R"),
        ]
        out = qo.order(issues, set())
        self.assertEqual(keys(out["startable"]), ["D", "A", "P", "R"])
        self.assertEqual(out["startable"][1]["blocks_total"], 2)
        self.assertEqual(out["startable"][1]["blocks_direct"], 1)

    def test_unknown_blocker_is_open(self):
        out = qo.order([issue("A", links=[blocked_by("Z", category=None, name=None)])], set())
        self.assertEqual(keys(out["startable"]), [])
        self.assertEqual(out["waiting"][0]["open_blockers"], ["Z"])

    def test_done_blocker_from_link_category(self):
        out = qo.order([issue("A", links=[blocked_by("X", category="done", name="Done")])], set())
        self.assertEqual(keys(out["startable"]), ["A"])

    def test_busy_excluded(self):
        out = qo.order([issue("A"), issue("B")], {"A"})
        self.assertEqual(keys(out["startable"]), ["B"])
        self.assertEqual(out["busy"], ["A"])

    def test_in_progress_listed_as_doing(self):
        out = qo.order([issue("A", status="In Progress"), issue("B")], set())
        self.assertEqual(keys(out["doing"]), ["A"])
        self.assertEqual(keys(out["startable"]), ["B"])

    def test_relates_ignored(self):
        out = qo.order([issue("A", links=[relates("B")]), issue("B")], set())
        self.assertEqual(keys(out["startable"]), ["A", "B"])

    def test_cycle_terminates(self):
        out = qo.order([issue("A", links=[blocks("B")]), issue("B", links=[blocks("A")])], set())
        self.assertEqual(keys(out["startable"]), [])
        self.assertEqual(sorted(keys(out["waiting"])), ["A", "B"])

    def test_status_name_from_link_category(self):
        issues = [
            issue("M", status="Done", links=[blocks("K", category="new", name="Ready for Dev")]),
            issue("K", status="Ready for Dev"),
        ]
        out = qo.order(issues, set())
        self.assertEqual(keys(out["startable"]), ["K"])


class LoadTest(unittest.TestCase):
    def test_mcp_text_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            wrapped = os.path.join(tmp, "wrapped.txt")
            with open(wrapped, "w") as fh:
                json.dump([{"type": "text", "text": json.dumps({"total": 2, "issues": [issue("A"), issue("B")]})}], fh)
            plain = os.path.join(tmp, "plain.json")
            with open(plain, "w") as fh:
                json.dump({"issues": [issue("B", status="Done"), issue("C")]}, fh)
            loaded = qo.load_issues([wrapped, plain])
            self.assertEqual(keys(loaded), ["A", "B", "C"])
            self.assertEqual(loaded[1]["status"], "To Do")


if __name__ == "__main__":
    unittest.main()
