import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import quota_budget as qb

NOW = 1_800_000_000.0
HOUR = 3600.0
DAY = 86400.0


def seven(value, resets_in_s):
    return {"value": float(value), "resets_at": NOW + resets_in_s}


def five(value, resets_in_s):
    return {"value": float(value), "resets_at": NOW + resets_in_s}


def reading(age_s, five_hour=None, seven_day=None):
    return {"ts": NOW - age_s, "five_hour": five_hour, "seven_day": seven_day}


def shift_for(window, u7_start=59.0, allowance=8.0, hours_done=1.0, hours_left=6.0, share=1.0):
    return {
        "start_ts": NOW - hours_done * HOUR,
        "end_ts": NOW + hours_left * HOUR,
        "share": share,
        "u7_start": u7_start,
        "resets7_at": window["resets_at"],
        "b7_start": allowance / share,
        "allowance": allowance,
    }


class BudgetTest(unittest.TestCase):
    def test_budget_matches_un_examples(self):
        self.assertAlmostEqual(qb.window_budget(13, NOW + 4.5 * HOUR, NOW, 1), 19.33, places=2)
        self.assertAlmostEqual(qb.window_budget(14, NOW + 6.5 * DAY, NOW, 24), 13.23, places=2)

    def test_budget_none_after_reset(self):
        self.assertIsNone(qb.window_budget(40, NOW - 1, NOW, 24))


class BurnTest(unittest.TestCase):
    def test_burn_uses_same_window_and_min_gap(self):
        win = seven(52, 3 * DAY)
        history = [
            reading(1800, seven_day={"value": 50.0, "resets_at": win["resets_at"]}),
            reading(300, seven_day={"value": 51.0, "resets_at": win["resets_at"]}),
        ]
        self.assertAlmostEqual(qb.burn_rate(history, "seven_day", win, NOW), 4.0, places=6)

    def test_burn_ignores_other_window(self):
        win = seven(5, 7 * DAY)
        history = [reading(1800, seven_day={"value": 90.0, "resets_at": NOW - 5 * HOUR})]
        self.assertIsNone(qb.burn_rate(history, "seven_day", win, NOW))

    def test_burn_uses_longest_gap(self):
        win = seven(52, 3 * DAY)
        history = [
            reading(2 * HOUR, seven_day={"value": 48.0, "resets_at": win["resets_at"]}),
            reading(1800, seven_day={"value": 51.5, "resets_at": win["resets_at"]}),
        ]
        self.assertAlmostEqual(qb.burn_rate(history, "seven_day", win, NOW), 2.0, places=6)


class EvaluateTest(unittest.TestCase):
    def setUp(self):
        self.win = seven(61, 5 * DAY)

    def history_with(self, value, age_s=1800):
        return [reading(age_s, seven_day={"value": value, "resets_at": self.win["resets_at"]})]

    def test_seven_day_only_on_pace(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.5), shift_for(self.win), NOW)
        self.assertEqual(out["verdict"], "ON")
        self.assertIsNone(out["five_hour"])
        self.assertAlmostEqual(out["seven_day"]["allowed_per_hour"], 1.0, places=6)
        self.assertAlmostEqual(out["seven_day"]["spent"], 2.0, places=6)

    def test_over_when_fast(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(57.0, age_s=2 * HOUR), shift_for(self.win), NOW)
        self.assertEqual(out["verdict"], "OVER")

    def test_under_when_slow(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.9, age_s=3 * HOUR), shift_for(self.win), NOW)
        self.assertEqual(out["verdict"], "UNDER")

    def test_one_quantum_step_is_not_over(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.0), shift_for(self.win), NOW)
        self.assertEqual(out["verdict"], "ON")

    def test_short_gap_cannot_prove_under(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.75), shift_for(self.win), NOW)
        self.assertEqual(out["verdict"], "ON")

    def test_over_when_ahead_of_pace_line(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(61.0), shift_for(self.win, u7_start=58.5), NOW)
        self.assertEqual(out["verdict"], "OVER")
        self.assertTrue(any("pace line" in r for r in out["reasons"]))

    def test_over_when_allowance_spent(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.99), shift_for(self.win, u7_start=53.0), NOW)
        self.assertEqual(out["verdict"], "OVER")
        self.assertTrue(any("spent" in r for r in out["reasons"]))

    def test_unknown_without_history(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, [], shift_for(self.win), NOW)
        self.assertEqual(out["verdict"], "UNKNOWN")

    def test_unknown_when_state_missing(self):
        out = qb.evaluate(None, [], None, NOW)
        self.assertEqual(out["verdict"], "UNKNOWN")
        self.assertTrue(out["reasons"])

    def test_five_hour_over_beats_seven_day_unknown(self):
        fh = five(50, 2 * HOUR)
        state = {"five_hour": fh, "seven_day": self.win}
        history = [reading(1800, five_hour={"value": 30.0, "resets_at": fh["resets_at"]})]
        out = qb.evaluate(state, history, None, NOW)
        self.assertEqual(out["five_hour"]["verdict"], "OVER")
        self.assertEqual(out["seven_day"]["verdict"], "UNKNOWN")
        self.assertEqual(out["verdict"], "OVER")

    def test_five_hour_at_95_is_over(self):
        state = {"five_hour": five(96, 2 * HOUR), "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(61.0), None, NOW)
        self.assertEqual(out["five_hour"]["verdict"], "OVER")
        self.assertEqual(out["verdict"], "OVER")

    def test_no_shift_uses_daily_over_24(self):
        win = seven(59, 5.04 * DAY)
        state = {"five_hour": None, "seven_day": win}
        out = qb.evaluate(state, [], None, NOW)
        self.assertAlmostEqual(out["seven_day"]["budget_per_day"], 41 / 5.04, places=4)
        self.assertAlmostEqual(out["seven_day"]["allowed_per_hour"], 41 / 5.04 / 24, places=4)

    def test_rebase_after_seven_day_reset(self):
        old = {"value": 70.0, "resets_at": NOW - HOUR}
        new = seven(2, 7 * DAY)
        state = {"five_hour": None, "seven_day": new}
        history = [reading(1800, seven_day={"value": 1.5, "resets_at": new["resets_at"]})]
        out = qb.evaluate(state, history, shift_for(old, u7_start=65.0), NOW)
        self.assertTrue(any("reset" in r for r in out["reasons"]))
        self.assertAlmostEqual(out["seven_day"]["spent"], 2.0, places=6)
        self.assertAlmostEqual(out["seven_day"]["allowance"], 100 / 7, places=4)

    def test_reset_time_change_before_window_end_is_unknown(self):
        shift_window = {"value": 59.0, "resets_at": NOW + 2 * DAY}
        other_account = seven(1.5, 7 * DAY)
        state = {"five_hour": None, "seven_day": other_account}
        history = [reading(1800, seven_day={"value": 1.0, "resets_at": other_account["resets_at"]})]
        out = qb.evaluate(state, history, shift_for(shift_window), NOW)
        self.assertEqual(out["verdict"], "UNKNOWN")
        self.assertTrue(any("another account" in r for r in out["reasons"]))

    def test_first_batch_ok_when_only_history_missing(self):
        state = {"five_hour": five(10, 3 * HOUR), "seven_day": self.win}
        out = qb.evaluate(state, [], shift_for(self.win, u7_start=61.0), NOW)
        self.assertEqual(out["verdict"], "UNKNOWN")
        self.assertTrue(out["first_batch_ok"])

    def test_first_batch_not_ok_when_state_missing_or_over(self):
        self.assertFalse(qb.evaluate(None, [], None, NOW)["first_batch_ok"])
        state = {"five_hour": five(96, 2 * HOUR), "seven_day": self.win}
        self.assertFalse(qb.evaluate(state, [], None, NOW)["first_batch_ok"])

    def test_seven_day_rolled_over_is_projected_at_zero(self):
        state = {"five_hour": None, "seven_day": {"value": 54.0, "resets_at": NOW - HOUR}}
        out = qb.evaluate(state, [], None, NOW)
        self.assertEqual(out["seven_day"]["used"], 0.0)
        self.assertAlmostEqual(out["seven_day"]["resets_at"], NOW - HOUR + 7 * DAY, places=3)
        self.assertTrue(out["first_batch_ok"])
        self.assertTrue(any("rolled over" in r for r in out["reasons"]))

    def test_five_hour_rolled_over_is_projected_at_zero(self):
        state = {"five_hour": {"value": 100.0, "resets_at": NOW - HOUR}, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(61.0), None, NOW)
        self.assertEqual(out["five_hour"]["used"], 0.0)
        self.assertAlmostEqual(out["five_hour"]["budget_per_hour"], 20.0, places=4)
        self.assertNotEqual(out["verdict"], "OVER")

    def test_projected_shift_adopts_the_real_reset(self):
        projected = {"value": 0.0, "resets_at": NOW + 7 * DAY}
        real = seven(1.0, 7 * DAY + 600)
        state = {"five_hour": None, "seven_day": real}
        shift = {**shift_for(projected, u7_start=0.0), "projected": True}
        out = qb.evaluate(state, [reading(1800, seven_day={"value": 1.0, "resets_at": real["resets_at"]})], shift, NOW)
        self.assertNotEqual(out["verdict"], "UNKNOWN")
        self.assertFalse(any("another account" in r for r in out["reasons"]))

    def test_shift_hours_left_reported(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.5), shift_for(self.win, hours_left=0.5), NOW)
        self.assertAlmostEqual(out["shift_hours_left"], 0.5, places=6)

    def test_stale_state_flagged(self):
        state = {"five_hour": None, "seven_day": self.win}
        out = qb.evaluate(state, self.history_with(60.5), shift_for(self.win), NOW, state_age_s=3000)
        self.assertTrue(any("min old" in r for r in out["reasons"]))

    def test_shift_ignored_after_its_end(self):
        state = {"five_hour": None, "seven_day": self.win}
        ended = shift_for(self.win, u7_start=10.0, hours_done=7.0, hours_left=-0.1)
        out = qb.evaluate(state, self.history_with(60.5), ended, NOW)
        self.assertIsNone(out["seven_day"]["allowance"])
        self.assertIsNone(out["shift_hours_left"])
        self.assertTrue(any("shift ended" in r for r in out["reasons"]))


class StartShiftTest(unittest.TestCase):
    def test_start_shift_allowance(self):
        state = {"five_hour": None, "seven_day": seven(59, 5.04 * DAY)}
        sh = qb.start_shift(state, NOW, "07:30", 1.0)
        self.assertAlmostEqual(sh["b7_start"], 8.13, places=2)
        self.assertAlmostEqual(sh["allowance"], 8.13, places=2)
        self.assertEqual(sh["u7_start"], 59.0)

    def test_start_shift_caps_allowance_at_remaining(self):
        state = {"five_hour": None, "seven_day": seven(54, 0.14 * DAY)}
        sh = qb.start_shift(state, NOW, "07:30", 1.0)
        self.assertAlmostEqual(sh["allowance"], 46.0, places=4)

    def test_start_shift_after_rollover_projects_a_fresh_window(self):
        state = {"five_hour": None, "seven_day": {"value": 54.0, "resets_at": NOW - HOUR}}
        sh = qb.start_shift(state, NOW, "07:30", 1.0)
        self.assertEqual(sh["u7_start"], 0.0)
        self.assertTrue(sh["projected"])
        self.assertAlmostEqual(sh["b7_start"], 100.0 / ((7 * DAY - HOUR) / DAY), places=4)

    def test_until_crosses_midnight(self):
        state_for = lambda now: {"five_hour": None, "seven_day": {"value": 10.0, "resets_at": now + 3 * DAY}}
        late = datetime.datetime(2026, 12, 2, 23, 0).timestamp()
        early = datetime.datetime(2026, 12, 3, 1, 0).timestamp()
        target = datetime.datetime(2026, 12, 3, 7, 30).timestamp()
        self.assertEqual(qb.start_shift(state_for(late), late, "07:30", 1.0)["end_ts"], target)
        self.assertEqual(qb.start_shift(state_for(early), early, "07:30", 1.0)["end_ts"], target)


class MainTest(unittest.TestCase):
    def run_main(self, args, state_dir):
        buf = io.StringIO()
        old = os.environ.get("NIGHT_SHIFT_STATE_DIR")
        os.environ["NIGHT_SHIFT_STATE_DIR"] = state_dir
        try:
            with redirect_stdout(buf):
                code = qb.main(args)
        finally:
            if old is None:
                os.environ.pop("NIGHT_SHIFT_STATE_DIR", None)
            else:
                os.environ["NIGHT_SHIFT_STATE_DIR"] = old
        return code, buf.getvalue()

    def test_main_exit_codes_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            capped = os.path.join(tmp, "capped.json")
            with open(capped, "w") as fh:
                json.dump({"seven_day": {"value": 99.9, "resets_at": 4_102_444_800}}, fh)
            code, _ = self.run_main(["--key", "t", "--state-file", capped], tmp)
            self.assertEqual(code, 10)
            hist = os.path.join(tmp, "quota-t.jsonl")
            with open(hist) as fh:
                self.assertEqual(len(fh.read().splitlines()), 1)
            code, _ = self.run_main(["--key", "t", "--state-file", os.path.join(tmp, "missing.json")], tmp)
            self.assertEqual(code, 12)

    def write_state(self, tmp, value=40):
        path = os.path.join(tmp, "state.json")
        with open(path, "w") as fh:
            json.dump({"seven_day": {"value": value, "resets_at": 4_102_444_800}}, fh)
        return path

    def test_start_exits_zero_on_fresh_night(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_main(["--key", "t", "--state-file", self.write_state(tmp), "--start", "--until", "07:30"], tmp)
            self.assertEqual(code, 0)
            self.assertIn("first batch", out)

    def test_start_refuses_live_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = self.write_state(tmp)
            self.run_main(["--key", "t", "--state-file", state, "--start", "--until", "07:30"], tmp)
            shift_path = os.path.join(tmp, "shift-t.json")
            with open(shift_path) as fh:
                before = fh.read()
            code, _ = self.run_main(["--key", "t", "--state-file", state, "--start", "--until", "07:30"], tmp)
            self.assertEqual(code, 2)
            with open(shift_path) as fh:
                self.assertEqual(fh.read(), before)
            code, _ = self.run_main(["--key", "t", "--state-file", state, "--start", "--until", "07:30", "--restart"], tmp)
            self.assertEqual(code, 0)

    def test_start_rejects_bad_until(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ("0730", "25:00", "7.30"):
                code, _ = self.run_main(["--key", "t", "--state-file", self.write_state(tmp), "--start", "--until", bad], tmp)
                self.assertEqual(code, 2, bad)

    def test_check_age_uses_display_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = os.path.join(tmp, "state.json")
            display_file = os.path.join(tmp, "display.json")
            with open(state_file, "w") as fh:
                json.dump({"seven_day": {"value": 40, "resets_at": NOW + 3 * DAY}}, fh)
            with open(display_file, "w") as fh:
                fh.write("{}")
            os.utime(state_file, (NOW - 3600, NOW - 3600))
            os.utime(display_file, (NOW - 30, NOW - 30))
            out = qb.check("t", NOW, tmp, state_file=state_file, record=False, display_file=display_file)
            self.assertAlmostEqual(out["state_age_s"], 30, delta=1)
            out = qb.check("t", NOW, tmp, state_file=state_file, record=False)
            self.assertAlmostEqual(out["state_age_s"], 3600, delta=1)


if __name__ == "__main__":
    unittest.main()
