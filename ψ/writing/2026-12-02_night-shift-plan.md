# /night-shift + /close-window Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two global skills: `/night-shift` (PM runs the sprint overnight with pacing, parking and compaction) and `/close-window` (a ticket window reports, runs rrr, PM kills it), plus three tested scripts.

**Architecture:** Skill text carries the protocol; the PM keeps using its own project window tools. Three stdlib Python scripts do what a script can prove: quota pacing, per-window state and context size, ticket order by blocking. Window state lives in a tmux window option `@ns_state`.

**Tech Stack:** python3 (3.14, stdlib only, run with `python3 -I`), unittest, tmux, Claude Code session registry and transcripts.

**Spec:** `ψ/writing/2026-12-02_night-shift-design.md`

## Global Constraints

- Paths: `S=~/ghq/github.com/switchaphon/leica-oracle/.claude/skills/night-shift`, `C=.../close-window`; symlinked from `~/.claude/skills/`.
- No comments in source files (house rule); usage goes in argparse `description` / `help`.
- No un-typeable characters in any file (Rule 7): no em/en dash, curly quotes, ellipsis char, arrow chars, `×≤≥≈`, NBSP.
- State dir: env `NIGHT_SHIFT_STATE_DIR`, default `~/.claude/night-shift`. Quota state: `~/.claude/.runcat-<key>.state.json`.
- Exit codes (quota): 0 UNDER or ON, 10 OVER, 12 UNKNOWN, 2 usage (mirrors codex-wp).
- Thresholds: OVER if burn > 1.1 x allowed, allowance spent, or u5 >= 95; UNDER if every burn < 0.7 x allowed. Burn needs a reading 20 min to 3 h old in the same window. Compact at 750000. Batch 3, max active 15. Machine ok: load5 <= 3 x CPUs and free memory >= 20%.
- No `git commit` without Un's word (git-workflow rule): every task ends with files left in the working tree.
- Tests: `cd $S && python3 -I -m unittest discover -s tests -v`; each test file puts `$S/scripts` on `sys.path`.

## Review Focus

1. Quota state file not refreshed for a long time (all windows idle, or the wrong account wrote it) -> the result must say how old the reading is (`reasons` contains "min old" past 45 min).
2. Transcript where the last assistant message lies further back than the tail read -> `context_tokens` falls back to a full scan instead of returning None.
3. A ticket's own status name is not in the default lists, but the same key appears as a linked issue with `statusCategory` -> classify from the category.
4. `--until 07:30` given at 23:00 and at 01:00 -> end is the next 07:30 in both cases.
5. Two windows share a name when the PM kills one -> the PM part of `/close-window` refuses unless exactly one match (checked in the application read, Task 6).

---

### Task 1: quota_budget.py

**Files:** Create `$S/scripts/quota_budget.py` · Test `$S/tests/test_quota_budget.py`

**Interfaces (produces):**
- `read_state(path: str) -> dict | None` -> `{"five_hour": {"value": float, "resets_at": int} | None, "seven_day": ... | None}`; None when unreadable.
- `window_budget(value: float, resets_at: float, now: float, unit_hours: float) -> float | None` = `(100 - value) / ((resets_at - now) / 3600 / unit_hours)`; None when `resets_at <= now`.
- `burn_rate(history: list[dict], window: str, current: dict, now: float) -> float | None` (%/hour).
- `start_shift(state: dict, now: float, until_hhmm: str, share: float) -> dict` keys `start_ts end_ts share u7_start resets7_at b7_start allowance`.
- `evaluate(state, history, shift, now, state_age_s=None) -> dict` keys `verdict reasons five_hour seven_day`; `seven_day` has `used days_left budget_per_day burn_per_hour allowed_per_hour allowance spent`.
- `check(key: str, now: float, state_dir: str, state_file: str | None = None, record: bool = True) -> dict` reads state, history, shift; evaluates; appends the reading (dedupe: same values within 60 s).
- CLI: `[--key K] [--json] [--state-file P] [--start --until HH:MM [--share F]] [--end]`; key default env `CLAUDE_TOKEN_NAME`. `--end` renames the shift file to `shift-K.<YYYY-MM-DD>.json`.

- [ ] Step 1: Write tests: `test_budget_matches_un_examples` (13% with 4.5 h -> 19.33 per hour; 14% with 6.5 d -> 13.23 per day, `assertAlmostEqual(..., places=2)`), `test_budget_none_after_reset`, `test_burn_uses_same_window_and_min_gap` (readings -30 min 50% and -5 min 51%, now 52% -> 4.0), `test_burn_ignores_other_window`, `test_seven_day_only_on_pace` (allowance 8, spent 2, 6 h left, burn 1.0 -> ON, `five_hour` None), `test_over_when_fast` (burn 2.0 -> OVER), `test_under_when_slow` (0.5 -> UNDER), `test_over_when_allowance_spent`, `test_unknown_without_history`, `test_unknown_when_state_missing`, `test_five_hour_over_beats_seven_day_unknown`, `test_five_hour_at_95_is_over`, `test_start_shift_allowance` (u7 59, 5.04 d left -> b7 8.13, share 1 -> allowance 8.13), `test_until_crosses_midnight` (23:00 and 01:00 both end at the next 07:30), `test_rebase_after_seven_day_reset` (reason contains "reset"), `test_no_shift_uses_daily_over_24`, `test_stale_state_flagged` (age 3000 s -> a reason with "min old"), `test_main_exit_codes_and_history` (temp dirs: OVER -> 10, UNKNOWN -> 12, history file grows by one line).
- [ ] Step 2: Run tests, expect ImportError / failures.
- [ ] Step 3: Implement. Rebase on a 7d reset: `u7_start = 0`, `allowance = share x B7_now x hours_left / shift_hours`.
- [ ] Step 4: Run tests, expect all pass.

### Task 2: queue_order.py

**Files:** Create `$S/scripts/queue_order.py` · Test `$S/tests/test_queue_order.py`

**Interfaces (produces):**
- `load_issues(paths: list[str]) -> list[dict]` accepts `{"issues": [...]}` or `[{"type": "text", "text": "<json>"}]`; keeps input order; first key wins.
- `order(issues: list[dict], busy: set[str], done_names: set[str] = DEFAULT_DONE, todo_names: set[str] = DEFAULT_TODO) -> dict` keys `startable` (`key summary blocks_total blocks_direct`), `waiting` (`key summary open_blockers`), `doing`, `busy`.
- `DEFAULT_DONE = {"Done", "Closed", "Resolved", "Cancelled", "Won't Do"}`, `DEFAULT_TODO = {"To Do", "Backlog", "Open", "Selected for Development"}`.
- CLI: `FILE... [--busy K1,K2] [--done-status ...] [--todo-status ...] [--json]`.

Link rule: only `type.name == "Blocks"`. `inwardIssue` X on A: A is blocked by X. `outwardIssue` Y on A: A blocks Y. A linked key's status comes from its own entry, else from the link's `statusCategory.key` (`done`, `new`, `indeterminate`); unknown counts as not done. Sort startable by `(-blocks_total, -blocks_direct, input index)`; `blocks_total` counts not-done keys reachable through blocks edges.

- [ ] Step 1: Write tests: `test_inward_means_blocked_by`, `test_outward_means_blocks`, `test_rank_transitive_then_direct_then_input`, `test_unknown_blocker_is_open`, `test_done_blocker_from_link_category`, `test_busy_excluded`, `test_relates_ignored`, `test_mcp_text_wrapper`, `test_cycle_terminates`, `test_status_name_from_link_category` (own status "Ready for Dev" unknown, linked elsewhere with category `new` -> startable).
- [ ] Step 2: Run, expect failures.
- [ ] Step 3: Implement.
- [ ] Step 4: Run, expect pass.

### Task 3: shift_status.py

**Files:** Create `$S/scripts/shift_status.py` · Test `$S/tests/test_shift_status.py`

**Interfaces:**
- Consumes: `quota_budget.check` (Task 1).
- `parse_tmux_windows(text: str) -> list[dict]` from lines `window_id\tindex\tname\tpanes\tns_state` -> `id index name panes state` (state None when empty).
- `load_registry(sessions_dir: str, tmux_session: str, is_alive) -> dict[str, dict]` window id -> newest live entry whose `tmux` starts with `<session>:`.
- `find_transcript(projects_dir: str, session_id: str) -> str | None`.
- `context_tokens(path: str, tail_bytes: int = 4_000_000) -> int | None` = input + cache_creation + cache_read of the last assistant message with `usage` and not `isSidechain`; full scan when the tail has none.
- `machine_status(load5: float, cpus: int, mem_free_pct: int | None) -> dict` keys `load5 cpus mem_free_pct ok reason`.
- `plan_actions(rows, quota_verdict, machine_ok, max_active, batch, compact_at, left_working, queue_left=None) -> dict` keys `active parked compact_now compact_later no_claude spawn hold_reason`.
- CLI: `--session S [--key K] [--compact-at N] [--max-active N] [--batch N] [--queue-left N] [--json]`; keeps `status-<session>.json` (names that were `working`) to count `left_working`.

Rules: active = state `working`. Parked = `ready blocked paused`. Compaction only for `working`: now when ctx >= compact_at, idle, one pane; later otherwise. `no_claude` = managed window with no live registry entry. Spawn: machine not ok, OVER or UNKNOWN -> 0; UNDER -> `min(batch, max_active - active)`; ON -> `min(batch, max_active - active, left_working)`; `queue_left == 0` -> 0.

- [ ] Step 1: Write tests: `test_parse_tmux_windows`, `test_registry_live_newest_per_window`, `test_context_last_main_chain_assistant` (600, sidechain 9999 ignored, after a compact record a newer 50 wins), `test_context_full_scan_fallback`, `test_context_missing_file`, `test_compact_now_vs_later`, `test_only_working_counts`, `test_spawn_rules` (UNDER 13/15 batch 3 -> 2; OVER -> 0; UNKNOWN -> 0; machine bad -> 0; ON with 2 left -> 2; queue 0 -> 0), `test_machine_thresholds` (load5 25 on 8 CPUs -> not ok; 15% free -> not ok), `test_no_claude_flag`.
- [ ] Step 2: Run, expect failures.
- [ ] Step 3: Implement (`os.getloadavg`, `os.cpu_count`, `memory_pressure -Q` when present, `tmux list-windows -t S -F ...`).
- [ ] Step 4: Run, expect pass.

### Task 4: /night-shift skill text

**Files:** Create `$S/SKILL.md`, `$S/templates/goal.md`, `$S/templates/brief.md`, `$S/templates/ready.md`, `$S/templates/morning.md`

Content per the spec sections Start / Tick / Messages / Pace / Compaction / Morning, defaults table, Un's values win, Un's decision policy verbatim, codex review gate, `@ns_state` table, red flags from last night (killing ready windows, `/goal` mid-sentence, no 5h brake on a 7d-only token, load spikes). Cron prompts short so a tick does not reload the skill.

- [ ] Step 1: Write the files.
- [ ] Step 2: Rule 7 scan: `grep -n -P '[\x{2014}\x{2013}\x{201C}\x{201D}\x{2018}\x{2019}\x{2026}\x{2192}\x{2190}\x{21D2}\x{00D7}\x{2264}\x{2265}\x{2248}\x{00A0}]'` over `$S` -> no output.

### Task 5: /close-window skill text

**Files:** Create `$C/SKILL.md`, `$C/templates/report.md`

Worker part (report, commit own paths, `/rrr`, tell PM, stop) and PM part (verify commits, log session id, kill by name with exactly-one check, recount). Triggering from the PM: raw keys `/close-window` into an idle one-pane window.

- [ ] Step 1: Write the files. Step 2: Rule 7 scan over `$C`.

### Task 6: install, live controls, application read

- [ ] Step 1: `ln -s $S ~/.claude/skills/night-shift` and `ln -s $C ~/.claude/skills/close-window` (both paths checked free on 2026-12-02).
- [ ] Step 2: `python3 -I $S/scripts/shift_status.py --session 04-pops-vet` -> every Claude window listed; ctx of two windows within 1% of the numbers on their status lines (`tmux capture-pane`).
- [ ] Step 3: `python3 -I $S/scripts/quota_budget.py --key 9th` -> 7d used 59% (or current), budget = (100 - used) / days left, verdict UNKNOWN on the first run (no history).
- [ ] Step 4: `python3 -I $S/scripts/queue_order.py <last night's saved search result>` -> output lists startable, waiting and doing; spot-check two tickets against Jira links in the file.
- [ ] Step 5: One fresh Sonnet agent reads each SKILL.md with a concrete scenario (01:20, 2 windows READY, one at 780K busy, quota OVER) and says what it does next; fix any gap it hits.
