# /night-shift and /close-window - design

2026-12-02 · Leica (Opus 5.5) for Un · status: approved in chat (Un changed "sprint 3" to "active sprint", the rest as proposed)

## Why

Un sleeps; a PM window keeps a project's sprint moving through ticket windows (Opus lead + codex-wp + codex review),
decides on Un's behalf, and reports in the morning. Un typed the order as a long paragraph every night. Two short
commands replace it and add four amendments:

- 1.1 the PM orders `/compact` before a window passes 800K tokens of context
- 1.2 a ticket that reaches ready to ship keeps its window open (it does not count toward the cap); this morning
  8 tickets had to be resumed with `claude --resume` because their windows were killed at ready to ship
- 1.3 pace the account: hourly budget = (100 - used 5h) / hours to the 5h reset, daily budget = (100 - used 7d) / days
  to the 7d reset
- 1.4 follow the principles of yetone/magpie

## Facts found (2026-12-02 16:00)

- The fleet token `9th` has no 5h window, only 7d: 59%, reset Mon 7 Dec 17:00, so about 8%/day. The 5h cap used to be
  the brake that paused every window overnight (pops-vet-oracle memory `reference_overnight-quota-burn-rates`); 9th has
  none, and went from 6% (01:21, PM goal file) to 59%.
- `/goal` is a real built-in (Claude Code 2.1.334, a stop check), but only when typed at the start of a message. Last
  night it sat mid-sentence: no stop check ran (all 67 Stop-hook records were afplay/Orca). The PM stayed up on window
  messages and `sleep 1500`.
- The PM already owns battle-tested window tools in pops-vet-oracle `ψ/tools/`: `open-window.sh`, `hey-window.sh`,
  `compact-window.sh` (refuses busy or multi-pane windows), `pane-state.py`.
- `~/.claude/sessions/<pid>.json` maps a live Claude process to `sessionId`, `tmux` (`session:@window.%pane`), `name`
  and `status` busy/idle. The transcript's last main-chain assistant `usage` gives the context size
  (input + cache_creation + cache_read).
- Quota per token key: `~/.claude/.runcat-<key>.state.json` (`five_hour` / `seven_day`: `value`, `resets_at`), written
  on every statusline render.
- `codex review --base <branch>` exists (codex-cli 0.166.0). It does not take a codex-wp slot (fleet cap 3, flock in
  codex-wp's state dir).
- `maw token apply` restarts every idle pane of a whole session onto a token; it cannot move one window.
- Jira MCP `jira_search_issues` returns `{issues: [{key, summary, status, issuelinks}]}`; each link carries
  `type.name` ("Blocks") and `inwardIssue` (this issue is blocked by it) or `outwardIssue` (this issue blocks it), with
  the linked issue's `statusCategory.key`.
- magpie is an account gateway, not an orchestrator. Principles used here: "A failed read, parse or hash means
  "unknown"" · "magpie's default never overrides a value the user set" · route to the plan "that renews soonest" ·
  per-account concurrency · wait for the reset and go on unattended · a reviewer that answers APPROVE or REDO.

## Decisions

| Topic | Decision | Whose |
|---|---|---|
| Sprint scope | the board's active sprint(s) at run time (`sprint in openSprints()`); `sprint N` in the invocation overrides | Un |
| Home | global skills in `leica-oracle/.claude/skills/{night-shift,close-window}`, symlinked into `~/.claude/skills/` like `/handover` | Leica |
| Tokens | the PM repo's token only; pooling several accounts magpie-style is a later step (needs a per-window launch) | Leica |
| Keep-alive | a session cron heartbeat (`CronCreate`, every ~20 min) plus window messages; no `/goal` | Leica |
| Night allowance | one day's budget, `share x B7` at shift start, share 1.0; spread evenly over the shift | Leica |
| Compaction | trigger at 750K (50K margin below 800K for a ~20 min tick), only when the window is idle and has one pane | Leica |
| rrr timing | at the real end, with `/close-window`, not at ready to ship | Leica |
| codex review | gate with `codex-wp check --model gpt-6.1-sol`; HOLD / UNAVAILABLE -> Sonnet reviewer labelled FALLBACK | Leica |
| Unknown | an unreadable quota or context means UNKNOWN: open nothing new beyond the first batch | magpie |
| Un's values | anything Un types in the invocation beats a default | magpie |

Why the night may spend a full day's budget: if only the night uses the token, spending B7 = remaining / days_left each
night reaches exactly 100% at the reset, never earlier. Daytime use on top lowers the next day's B7 by itself.

## Non-goals and anti-goals

- No pooling of accounts, no magpie install (it reads the Keychain and proxies all traffic).
- No change to pops-vet-oracle's own tools or rules files.
- Anti-goal: a PM that kills a ready-to-ship window, or opens windows while the quota is unknown or over pace.
- Anti-goal: a night that burns a week of quota because nothing brakes (last night).

## Components

### Window states (tmux window option `@ns_state`)

| value | meaning | counts toward max active |
|---|---|---|
| `working` | ticket in progress | yes |
| `ready` | ready to ship, waiting for Un's `!` lines; window kept open | no |
| `blocked` | needs Un or another window | no |
| `paused` | PM paused it for quota | no |
| unset | not managed by the night shift (PM windows, older windows) | no |

### scripts (python3 stdlib, tests in `tests/`, run with `python3 -I`)

- `quota_budget.py --key K [--start --until HH:MM --share F] [--json]`: Un's two formulas, burn rates from its own
  history (`~/.claude/night-shift/quota-K.jsonl`), the night allowance from the shift file
  (`~/.claude/night-shift/shift-K.json`), verdict UNDER / ON / OVER / UNKNOWN. Exit 0 UNDER or ON, 10 OVER, 12 UNKNOWN.
- `shift_status.py --session S [--key K] [--compact-at N] [--max-active N] [--json]`: one table per tick: window, state,
  busy/idle, context tokens, panes, flags (COMPACT now / at next idle, NO-CLAUDE), active count, load and free memory,
  the quota verdict, and what is due (compact, spawn up to N, hold).
- `queue_order.py <search.json>... [--busy KEYS]`: startable tickets (To Do, every blocker done, not in a window)
  ordered by how many open tickets they block, transitively, then directly, then Jira order; waiting tickets with their
  open blockers. An unknown blocker status counts as open.

### Pace rule (7d always, 5h when the account has it)

- B5 = (100 - u5) / hours to the 5h reset, burn5 from history in the same 5h window.
- B7 = (100 - u7) / days to the 7d reset. Allowance = share x B7 at shift start. Allowed rate = (allowance - spent) /
  hours left in the shift.
- RunCat stores whole percents (live check 2026-12-02), so a burn is measured against the OLDEST reading 20 min to 3 h
  back in the same window, and a verdict is only given outside a +-1% quantum: OVER if (delta - 1) / gap > 1.1 x
  allowed, UNDER if (delta + 1) / gap < 0.7 x allowed, otherwise ON.
- OVER also when the allowance is spent, when spent > pace line + 1% (pace line = allowance x elapsed fraction of the
  shift; not after a 7d reset), or when u5 >= 95. No history yet, missing or reset-passed state: UNKNOWN.
- Freshness: the newest mtime of `~/.claude/runcat-<key>.json` (rewritten each minute) and the state file (rewritten
  only when a value changes).
- Without a shift file (a daytime check), the 7d allowed rate is B7 / 24.

PM action: UNDER -> open up to 3 (batch) if active < max and the machine is fine · ON -> open only to replace windows
that left `working` · OVER -> open none; above 1.5 x allowed, pause the lowest-priority working window · UNKNOWN ->
open none (first tick: the first batch only).

### /night-shift (PM window)

Start once: read the time, the token, the quota (`--start`), the machine; resolve the active sprint; a Haiku agent runs
the Jira search (Rule 9); `queue_order.py`; write tonight's goal file from `templates/goal.md`; open the first batch
with the project's window tools and a brief from `templates/brief.md`; set `@ns_state working`; `CronCreate` the
heartbeat and the one-shot morning job.

Each tick (heartbeat or window message): `shift_status.py`, handle messages (QUESTION, LINES, READY, BLOCKED, CLOSE),
compact what is due, pace, open the next batch, log to the night log.

Morning (end time, or the queue is empty and nothing works): the morning report from `templates/morning.md`, delete
the cron jobs.

### /close-window (ticket window, any time)

Worker: close report from `templates/report.md` committed with `git commit -- <paths>`, `/rrr` and commit, tell the PM
"rrr done, ready to close" with both commits, stop (never closes itself). PM: verify both commits, log the session id,
kill the window by name (index resolved at run time, refuse when not exactly one), recount.

## Verification

- Unit tests first for the three scripts (fixtures for the registry, transcripts with sidechain and compact records,
  tmux output, MCP search output, quota state across a reset).
- Positive controls on live data, read-only: `shift_status.py` against `04-pops-vet` (context sizes must match each
  window's statusline), `quota_budget.py` against `9th`, `queue_order.py` against last night's saved search result.
- One application read of each SKILL.md by a fresh Sonnet agent on a concrete scenario.

## Left to the builder

Exact wording of the templates; thresholds for the machine gate (default load5 <= 3 x CPUs and free memory >= 20%);
dedupe of identical history readings.
