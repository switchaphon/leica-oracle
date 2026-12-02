# night-shift build ledger (copied from the git-ignored executing-plans workspace)

# SDD ledger - plan: ~/ghq/github.com/switchaphon/leica-oracle/ψ/writing/2026-12-02_night-shift-plan.md
Spec: ~/ghq/github.com/switchaphon/leica-oracle/ψ/writing/2026-12-02_night-shift-design.md
Pre-flight: T1 produces check(key, now, state_dir, state_file=None, record=True) -> dict with verdict UNDER|ON|OVER|UNKNOWN; T3 consumes the same signature and verdict words: consistent.
Setup: Ruling: work in place in the shared checkout (new untracked dirs under .claude/skills only), no worktree, no commits - git-workflow rule forbids commits without Un's word, and the skills must sit at a stable path for the ~/.claude/skills symlink - cost if wrong: a git clean in another window could delete untracked files (recoverable from this session's Write history).
Task 1: complete (commits aea96ba..aea96ba, tests: python3 -I -m unittest discover -s .claude/skills/night-shift/tests -> OK)
Task 1: Ruling: added test_shift_ignored_long_after_its_end (a shift file left from an old night would pin daytime checks to OVER) - spec says nothing - cost if wrong: none, it only drops a shift 3 h past its end
Task 2: complete (commits aea96ba..aea96ba, tests: python3 -I -m unittest discover -s .claude/skills/night-shift/tests -> OK)
Task 2: Ruling: added test_in_progress_listed_as_doing (the plan lists a doing bucket but no test pinned it) - cost if wrong: none
Task 3: Ruling: burn uses the OLDEST reading 20 min to 3 h back (longest gap) and decides only outside a +-1% quantum (OVER if (delta-1)/gap > 1.1 x allowed, UNDER if (delta+1)/gap < 0.7 x allowed) - live check showed RunCat stores whole percents, so a 20 min gap at ~1%/h sees 0 or 1 and would flip UNDER/OVER - cost if wrong: slower ramp-up early in the night.
Task 3: Ruling: OVER also when spent > pace line + 1% (allowance x elapsed fraction; skipped after a 7d-reset rebase) - catches a burst at the start of the night - cost if wrong: holds new windows after the first batch until the line catches up.
Task 3: Ruling: quota freshness = newest mtime of ~/.claude/runcat-<key>.json (rewritten each minute) and the state file (rewritten only on change) - live check flagged "51 min old" on a current reading - cost if wrong: none.
Task 3: Ruling: added --peek to shift_status (no quota history, no working set) so a re-check inside one tick does not reset left_working - cost if wrong: none.
Task 3: complete (commits aea96ba..aea96ba, tests: python3 -I -m unittest discover -s .claude/skills/night-shift/tests -> OK)
Task 4: Ruling: added shift_status.py --whoami (pane_session, test_pane_session_finds_own_entry RED->GREEN, live check returned this session's id) - the old rule "newest .jsonl in the project folder" picks another window's session when many windows share one oracle repo - cost if wrong: none.
Task 4: Ruling: first batch opens on UNDER, ON, or UNKNOWN whose only reason is no burn history; OVER waits - magpie unknown principle would block the first batch forever otherwise - cost if wrong: one batch of 3 opens before the first burn measurement.
Task 4: rule7 scan 0 hits, positive control (planted em dash + arrow) detected 2.
Task 4: complete (commits aea96ba..aea96ba, tests: python3 -I -m unittest discover -s .claude/skills/night-shift/tests -> OK)
Task 5: rule7 scan over close-window 0 hits (same scanner, control proven in Task 4).
Task 5: complete (commits aea96ba..aea96ba, tests: python3 -I -m unittest discover -s .claude/skills/night-shift/tests -> OK)
Task 6: step 1 symlinks ~/.claude/skills/{night-shift,close-window} created (both paths were free); both skills appear in the session skill list.
Task 6: step 2 live shift_status --peek on 04-pops-vet: 12 windows, ctx 260820 vs statusline 260.0k (win 1), 657514 vs 660.0k (win 11) -> within 1%; context window is 1.0M.
Task 6: step 3 live quota_budget --key 9th: 59% 7d, 5.01 d to Mon 07 Dec 17:00, budget 8.2%/day, UNKNOWN (no history), exit 12; history file started.
Task 6: step 4 queue_order on last night's saved search (8 issues): 6 startable, PV-711 and PV-1082 counts match their links by hand.
Task 6: Ruling: Start step 4 now demands the whole active sprint and every page - last night's 8-issue file gave PV-711 "blocks 2" where the PM's brief said 4 (the other two sit behind tickets outside the file) - cost if wrong: none.
Task 6: Ruling: final review takes file paths, not a git range - files are untracked (no commits without Un's word) - cost if wrong: none.
Task 6: step 5 application read (Sonnet, 3 scenarios): 11 gaps; all fixed in the skill text below.
Final review: Opus reviewer, 1 Critical, 8 Important, 8 Minor.
Final: fixed C1 --start exited 12 on every fresh night -> first_batch_ok field, --start exits 0 when only history is missing - test_start_exits_zero_on_fresh_night, test_first_batch_ok_when_only_history_missing RED->GREEN
Final: fixed I2 Tick ignored Un's batch/max/compact -> Tick command carries the flags, night.md header records them (text)
Final: fixed I3 paused counted as left working -> count_left_working keeps paused - test_paused_is_not_left_working RED->GREEN
Final: fixed I4 spawning near/after the shift end -> shift ignored once ended; no spawn under 45 min left - test_shift_ignored_after_its_end, test_no_spawn_near_shift_end RED->GREEN
Final: fixed I5 another account writing the key read as a 7d reset -> rebase only when the shift's own reset passed, else UNKNOWN "another account" - test_reset_time_change_before_window_end_is_unknown RED->GREEN
Final: fixed I6 context: synthetic/API-error records, re-compact after /compact, U+2028 splitting -> skip synthetic, postTokens after compact_boundary, split on b"\n" - three tests RED->GREEN
Final: fixed I7 tmux target "S:" on no match lands on the current window -> --set-state/--set-blocks/--resolve/--send refuse unless exactly one exact name; kill by window id from --find-session - test_resolve_window_exactly_one, test_send_refusal, test_find_by_session RED->GREEN; isolated-tmux control: --send typed the text, --set-state set the option
Final: fixed I8 --start overwrote a live shift -> refuses (exit 2) unless --restart; Route section in SKILL.md - test_start_refuses_live_shift RED->GREEN
Final: fixed I9 hey-window.sh refuses PM messages without --un-said -> goal.md, close-window and SKILL.md show the --un-said form (text)
Final: Ruling: M10 bad --until exited 12 (stop the night) - re-graded Important by effect - validated, exit 2 - test_start_rejects_bad_until RED->GREEN
Final: Ruling: M11 rebased allowance shrinking - fixed inside I5's rebase rewrite (allowance fixed at reset: share x 100/7 x fraction) - test_rebase_after_seven_day_reset asserts 100/7
Final: Ruling: M13 yesterday's status file counted as left working - re-graded Important (opens extra windows at the first tick) - load_previous_working ignores files older than 1 h - test_old_status_file_ignored RED->GREEN
Final: Ruling: M16 crashed working window kept its slot - re-graded Important - dead_sessions gives the last session id, Tick step 5 resumes or blocks - test_dead_session_reported RED->GREEN
Final: Ruling: M12 awk numeric compare, M14 reason-text match, M15 --busy comma list - closed by the resolver, first_batch_ok, and the Tools line - cost if wrong: none
Final: Ruling: added @ns_blocks + pause/resume due lines (Sonnet gap 2: "lowest priority" was undefined) - test_pause_picks_fewest_blocks, test_resume_before_spawn RED->GREEN
Final: Ruling: declined "stale reading changes the verdict" - spec asks only for a reason; magpie unknown applies to failed reads, not old ones - cost if wrong: a stale ON for up to one tick
Final: Ruling: declined "day windows stay unset" - Start step 3 now marks still-running ticket windows working, so they count toward max - cost if wrong: fewer new windows the first night
Final: minor (deferred): M17 __pycache__ is not git-ignored in a public repo (matters only on commit)
Final: Ruling: workspace kept (not deleted) - nothing is committed yet, the ledger is the only record of these rulings until Un says commit - cost if wrong: one ignored folder
After review (Un, 20:30): codex review probe on a throwaway repo: `codex review --base main -c model="gpt-6.1-sol"` header model gpt-6.1-sol, sandbox read-only, effort high, found the planted off-by-one (P2), 717 lines; Ruling: worker command is now `codex exec review --base <base> -m gpt-6.1-sol -c model_reasoning_effort="high" -o <evidence>/codex-review.md` (5-line file, same header, 27 s); P0/P1 = REDO, P2 = fix or reason, P3 = note - cost if wrong: none.
After review: Un will run tonight on token me (7d resets 00:00). Ruling: a rolled-over window with no fresh reading is projected at 0% (no turn on the key since the reset means no usage), start_shift projects a fresh week, a projected shift adopts the real reset within 1 day; allowance capped at 100 - u7 - tests test_seven_day_rolled_over_is_projected_at_zero, test_five_hour_rolled_over_is_projected_at_zero, test_projected_shift_adopts_the_real_reset, test_start_shift_caps_allowance_at_remaining, test_start_shift_after_rollover_projects_a_fresh_window RED->GREEN - without it --start exits 12 after midnight when nobody used me since the reset - cost if wrong: one batch opens on a projection.
After review: Ruling: shift_status holds new windows when the quota files are older than 45 min while windows work (new windows probably on another token) - test_stale_quota_holds_while_windows_work RED->GREEN.
After review: Un's rules 3-6 (pull, not push): windows leave a file + one last line (รอ PM / รอ Un / READY / BLOCKED) and wait; shift_status reads idle managed windows' screens read-only (capture-pane of the Claude pane, same cut as pops-vet peek-windows.sh) and lists those lines; PM ends each tick with "ต้องการ Un: ..."; windows report only when Un sends /close-window - tests ScreenTest x4 RED->GREEN, live check found the box on the PM pane. Ruling: at night the PM still answers รอ PM lines by the night policy (typing into that window), only รอ Un waits for Un - cost if wrong: Un wanted list-only even at night.
Un 2026-12-02 (evening): confirmed the rule-5 reading (at night the PM answers รอ PM lines by the night policy; only รอ Un waits for Un) and approved the push of feat/night-shift.
