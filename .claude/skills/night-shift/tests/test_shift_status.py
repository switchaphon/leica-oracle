import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import shift_status as ss


def assistant(inp, create, read, sidechain=False):
    rec = {"type": "assistant", "message": {"role": "assistant", "usage": {
        "input_tokens": inp, "cache_creation_input_tokens": create, "cache_read_input_tokens": read, "output_tokens": 7}}}
    if sidechain:
        rec["isSidechain"] = True
    return json.dumps(rec)


def user(text="hi"):
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}})


def row(name, state="working", busy="idle", panes=1, ctx=None, claude=True, blocks=None, index=0):
    return {"name": name, "state": state, "busy": busy, "panes": panes, "ctx": ctx, "claude": claude,
            "blocks": blocks, "index": index}


def synthetic_error():
    return json.dumps({"type": "assistant", "isApiErrorMessage": True, "message": {"role": "assistant", "model": "<synthetic>",
                       "usage": {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}})


def compact_boundary(post_tokens=None):
    rec = {"type": "system", "subtype": "compact_boundary"}
    if post_tokens is not None:
        rec["compactMetadata"] = {"trigger": "manual", "preTokens": 900000, "postTokens": post_tokens}
    return json.dumps(rec)


class ParseTest(unittest.TestCase):
    def test_parse_tmux_windows(self):
        rows = ss.parse_tmux_windows("@1\t1\tPV-786/PM\t1\t\n@22\t13\t690/786\t2\tworking\n")
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]["state"])
        self.assertEqual(rows[1], {"id": "@22", "index": 13, "name": "690/786", "panes": 2, "state": "working", "blocks": None})


class RegistryTest(unittest.TestCase):
    def test_registry_live_newest_per_window(self):
        entries = [
            {"pid": 111, "tmux": "S:@5.%9", "startedAt": 100, "sessionId": "old"},
            {"pid": 222, "tmux": "S:@5.%9", "startedAt": 200, "sessionId": "new"},
            {"pid": 333, "tmux": "S:@6.%10", "startedAt": 300, "sessionId": "dead"},
            {"pid": 444, "tmux": "OTHER:@5.%1", "startedAt": 400, "sessionId": "other"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for n, e in enumerate(entries):
                with open(os.path.join(tmp, f"{n}.json"), "w") as fh:
                    json.dump(e, fh)
            reg = ss.load_registry(tmp, "S", lambda pid: pid != 333)
        self.assertEqual(set(reg), {"@5"})
        self.assertEqual(reg["@5"]["sessionId"], "new")

    def test_pane_session_finds_own_entry(self):
        entries = [
            {"pid": 1, "tmux": "S:@5.%9", "startedAt": 100, "sessionId": "mine-old"},
            {"pid": 2, "tmux": "S:@5.%9", "startedAt": 200, "sessionId": "mine"},
            {"pid": 3, "tmux": "S:@5.%19", "startedAt": 300, "sessionId": "neighbour"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for n, e in enumerate(entries):
                with open(os.path.join(tmp, f"{n}.json"), "w") as fh:
                    json.dump(e, fh)
            self.assertEqual(ss.pane_session(tmp, "%9", lambda pid: True)["sessionId"], "mine")
            self.assertIsNone(ss.pane_session(tmp, "%7", lambda pid: True))


class ContextTest(unittest.TestCase):
    def write(self, tmp, lines):
        path = os.path.join(tmp, "t.jsonl")
        with open(path, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        return path

    def test_context_last_main_chain_assistant(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [user(), assistant(100, 200, 300), assistant(9999, 0, 0, sidechain=True), user()])
            self.assertEqual(ss.context_tokens(path), 600)
            path = self.write(tmp, [user(), assistant(100, 200, 300), json.dumps({"type": "system", "subtype": "compact_boundary"}), assistant(10, 40, 0)])
            self.assertEqual(ss.context_tokens(path), 50)

    def test_context_full_scan_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [assistant(1, 2, 3), user("x" * 5000)])
            self.assertEqual(ss.context_tokens(path, tail_bytes=1000), 6)

    def test_context_missing_file(self):
        self.assertIsNone(ss.context_tokens("/nonexistent/none.jsonl"))

    def test_context_skips_synthetic_error_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [assistant(100, 200, 300), synthetic_error()])
            self.assertEqual(ss.context_tokens(path), 600)

    def test_context_after_compact_uses_post_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [assistant(100, 200, 300), compact_boundary(28306)])
            self.assertEqual(ss.context_tokens(path), 28306)
            path = self.write(tmp, [assistant(100, 200, 300), compact_boundary()])
            self.assertIsNone(ss.context_tokens(path))

    def test_context_ignores_unicode_line_separators(self):
        rec = json.loads(assistant(100000, 100000, 100000))
        rec["message"]["content"] = [{"type": "text", "text": "line one line two\u0085end"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [assistant(40000, 40000, 40000), json.dumps(rec, ensure_ascii=False)])
            self.assertEqual(ss.context_tokens(path), 300000)


class PlanTest(unittest.TestCase):
    def plan(self, rows, verdict="UNDER", machine_ok=True, left=0, queue_left=None, max_active=15):
        return ss.plan_actions(rows, verdict, machine_ok, max_active, 3, 750_000, left, queue_left)

    def test_compact_now_vs_later(self):
        rows = [
            row("w1", ctx=760_000),
            row("w2", busy="busy", ctx=790_000),
            row("w3", panes=2, ctx=800_000),
            row("w4", ctx=700_000),
            row("w5", state="ready", ctx=900_000),
        ]
        out = self.plan(rows)
        self.assertEqual(out["compact_now"], ["w1"])
        self.assertEqual(out["compact_later"], ["w2", "w3"])

    def test_only_working_counts(self):
        rows = [row("a"), row("b"), row("c", state="ready"), row("d", state="blocked"), row("e", state="paused"), row("f", state=None)]
        out = self.plan(rows)
        self.assertEqual(out["active"], 2)
        self.assertEqual(out["parked"], 3)

    def test_spawn_rules(self):
        thirteen = [row(f"w{i}") for i in range(13)]
        five = [row(f"w{i}") for i in range(5)]
        self.assertEqual(self.plan(thirteen, "UNDER")["spawn"], 2)
        over = self.plan(five, "OVER")
        self.assertEqual(over["spawn"], 0)
        self.assertIn("OVER", over["hold_reason"])
        self.assertEqual(self.plan(five, "UNKNOWN")["spawn"], 0)
        self.assertEqual(self.plan(five, "UNDER", machine_ok=False)["spawn"], 0)
        self.assertEqual(self.plan(five, "ON", left=2)["spawn"], 2)
        self.assertEqual(self.plan(five, "ON", left=0)["spawn"], 0)
        empty = self.plan(five, "UNDER", queue_left=0)
        self.assertEqual(empty["spawn"], 0)
        self.assertIn("queue", empty["hold_reason"])
        self.assertEqual(self.plan(five, "UNDER", queue_left=1)["spawn"], 1)

    def test_no_claude_flag(self):
        out = self.plan([row("managed", claude=False), row("loose", state=None, claude=False)])
        self.assertEqual(out["no_claude"], ["managed"])

    def test_count_left_working(self):
        rows = [row("a"), row("b", state="ready")]
        self.assertEqual(ss.count_left_working(["a", "b", "c"], rows), 2)

    def test_paused_is_not_left_working(self):
        rows = [row("a"), row("b", state="paused"), row("c", state="ready")]
        self.assertEqual(ss.count_left_working(["a", "b", "c", "d"], rows), 2)

    def test_no_spawn_near_shift_end(self):
        out = ss.plan_actions([row("a")], "UNDER", True, 15, 3, 750_000, 0, None, None, 0.5)
        self.assertEqual(out["spawn"], 0)
        self.assertIn("45 min", out["hold_reason"])

    def test_pause_picks_fewest_blocks(self):
        rows = [row("w1", blocks=3, index=10), row("w2", blocks=0, index=11), row("w3", blocks=0, index=12), row("w4", index=9)]
        far = ss.plan_actions(rows, "OVER", True, 15, 3, 750_000, 0, None, 2.0)
        self.assertEqual(far["pause"], "w3")
        near = ss.plan_actions(rows, "OVER", True, 15, 3, 750_000, 0, None, 1.2)
        self.assertIsNone(near["pause"])

    def test_stale_quota_holds_while_windows_work(self):
        rows = [row("w1")]
        out = ss.plan_actions(rows, "UNDER", True, 15, 3, 750_000, 0, None, None, None, True)
        self.assertEqual(out["spawn"], 0)
        self.assertIn("not refreshed", out["hold_reason"])
        idle_night = ss.plan_actions([], "UNDER", True, 15, 3, 750_000, 0, None, None, None, True)
        self.assertEqual(idle_night["spawn"], 3)

    def test_resume_before_spawn(self):
        rows = [row(f"w{i}") for i in range(5)] + [row("p1", state="paused", blocks=1), row("p2", state="paused", blocks=4)]
        out = ss.plan_actions(rows, "UNDER", True, 15, 3, 750_000, 0)
        self.assertEqual(out["resume"], ["p2", "p1"])
        self.assertEqual(out["spawn"], 1)


class ResolveTest(unittest.TestCase):
    def test_resolve_window_exactly_one(self):
        rows = [{"id": "@1", "name": "786"}, {"id": "@2", "name": "0786"}, {"id": "@3", "name": "dup"}, {"id": "@4", "name": "dup"}]
        self.assertEqual(ss.resolve_window(rows, "786"), "@1")
        with self.assertRaises(ValueError):
            ss.resolve_window(rows, "dup")
        with self.assertRaises(ValueError):
            ss.resolve_window(rows, "none")

    def test_send_refusal(self):
        self.assertIsNone(ss.send_refusal(row("idle")))
        self.assertIn("busy", ss.send_refusal(row("busy", busy="busy")))
        self.assertIn("panes", ss.send_refusal(row("split", panes=2)))
        self.assertIsNone(ss.send_refusal(row("shell", busy=None, claude=False)))

    def test_find_by_session(self):
        rows = [{"id": "@1", "name": "690/786", "session_id": "aaa"}, {"id": "@2", "name": "690/786", "session_id": "bbb"},
                {"id": "@3", "name": "711/786", "session_id": None}]
        self.assertEqual(ss.find_by_session(rows, "bbb"), [("@2", "690/786")])
        self.assertEqual(ss.find_by_session(rows, "zzz"), [])

    def test_parse_reads_blocks(self):
        rows = ss.parse_tmux_windows("@9\t4\t711/786\t1\tworking\t2\n@10\t5\t720/786\t1\tworking\t\n")
        self.assertEqual(rows[0]["blocks"], 2)
        self.assertIsNone(rows[1]["blocks"])


SCREEN = """⏺ WP-2 ผ่าน verify แล้ว codex review APPROVE
  รอ PM: ตรวจบรรทัด push สามตัว · ψ/outbox/2026-12-03_02-10_720-to-786-pm_lines.md
  READY PV-720 · ψ/outbox/2026-12-03_02-40_720-to-786-pm_ready.md · รอ Un

────────────────────────────────────────
❯
────────────────────────────────────────
  ⏵⏵ auto mode on · 9th · ctx 312k/1.0M (31%)
"""


class ScreenTest(unittest.TestCase):
    def test_markers_above_the_input_box(self):
        self.assertEqual(ss.screen_markers(SCREEN), [
            "รอ PM: ตรวจบรรทัด push สามตัว · ψ/outbox/2026-12-03_02-10_720-to-786-pm_lines.md",
            "READY PV-720 · ψ/outbox/2026-12-03_02-40_720-to-786-pm_ready.md · รอ Un",
        ])

    def test_no_marker(self):
        self.assertEqual(ss.screen_markers("⏺ กำลังรัน test\n\n────\n❯ \n────\n  status\n"), [])

    def test_old_marker_beyond_last_lines_is_ignored(self):
        text = "BLOCKED PV-1 · old · x.md\n" + "\n".join(f"line {i}" for i in range(30)) + "\n────\n❯ \n────\n"
        self.assertEqual(ss.screen_markers(text, lines=12), [])

    def test_marker_words_inside_a_sentence_do_not_count(self):
        self.assertEqual(ss.screen_markers("⏺ ไฟล์ READY.md ยังไม่มี\n────\n❯ \n"), [])


class StatusFileTest(unittest.TestCase):
    def test_old_status_file_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "status.json")
            with open(path, "w") as fh:
                json.dump({"ts": 10_000.0, "working": ["a", "b"]}, fh)
            self.assertEqual(ss.load_previous_working(path, 10_000.0 + 7200), [])
            self.assertEqual(ss.load_previous_working(path, 10_000.0 + 600), ["a", "b"])

    def test_dead_session_reported(self):
        entries = [
            {"pid": 7, "tmux": "S:@6.%10", "startedAt": 300, "sessionId": "crashed"},
            {"pid": 8, "tmux": "S:@5.%9", "startedAt": 200, "sessionId": "alive"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for n, e in enumerate(entries):
                with open(os.path.join(tmp, f"{n}.json"), "w") as fh:
                    json.dump(e, fh)
            dead = ss.dead_sessions(tmp, "S", lambda pid: pid != 7)
        self.assertEqual({k: v["sessionId"] for k, v in dead.items()}, {"@6": "crashed"})


class MachineTest(unittest.TestCase):
    def test_machine_thresholds(self):
        self.assertFalse(ss.machine_status(25.0, 8, 50)["ok"])
        self.assertFalse(ss.machine_status(10.0, 8, 15)["ok"])
        self.assertTrue(ss.machine_status(10.0, 8, 41)["ok"])
        self.assertTrue(ss.machine_status(10.0, 8, None)["ok"])


if __name__ == "__main__":
    unittest.main()
