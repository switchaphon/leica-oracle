---
name: night-shift
description: 'Use when Un is going to sleep and hands a PM or coordinator window the sprint for the night - "/night-shift", "ผมจะไปนอนแล้ว", "ระหว่างผมนอน", "เปิดทีละ 3 ใบ", "max 15 windows", "พรุ่งนี้เช้ามารายงาน" - or asks a PM to keep opening ticket windows (Opus + codex-wp + codex review) and decide for him until morning. Also when a night-shift heartbeat fires ("night-shift tick", "night-shift morning").'
argument-hint: "[sprint N] [batch 3] [max 15] [until 07:30] [compact 750000] [share 1.0] [key <token>]"
---

# /night-shift

The PM keeps the sprint moving while Un sleeps: one tmux window per ticket (Opus lead, codex-wp implements, codex review
checks), the PM decides for Un, parks finished windows, paces the token, compacts big contexts, and reports in the morning.

Invocation: $ARGUMENTS

## Route

- Starts with `tick`: go to Tick. Starts with `morning`: go to Morning.
- Anything else is a new night: go to Start. If `quota_budget.py --start` answers "refused: a shift ... runs until",
  this night already started (you were compacted, or Un typed it again): read the header of tonight's `night.md` and go
  to Tick. Never a second goal file, first batch or set of cron jobs.

## Defaults (Un's standing order)

Anything Un typed in the invocation, or said tonight, beats this table (magpie: "a default never overrides a value the
user set"). Write the values in force into the `night.md` header and the goal file; every later command uses them.

| Setting | Default | Override |
|---|---|---|
| Sprint | the board's active sprint(s): `sprint in openSprints()` | `sprint N` |
| New windows per tick | 3 | `batch N` |
| Max active | 15 windows in state `working` | `max N` |
| End (morning report) | 07:30 local | `until HH:MM` |
| Compact a window at | 750000 context tokens (stays under 800K between ticks) | `compact N` |
| Night allowance | 1.0 x today's budget | `share F` |
| Token | the token new windows get: `maw token current` in the repo where the project tool opens windows | `key K` |
| Worker | Opus lead · `codex-wp run --model gpt-6.1-sol --effort high` · `codex review` | - |

## Tools

```bash
NS=~/.claude/skills/night-shift/scripts
TMUX_S=<your tmux session>     # tmux display-message -p -t "$TMUX_PANE" '#S'
python3 -I $NS/shift_status.py --session $TMUX_S --key <token> --max-active <max> --batch <batch> --compact-at <compact> --queue-left <startable>
python3 -I $NS/shift_status.py --session $TMUX_S --set-state '<window>=working'     # working|ready|blocked|paused|none
python3 -I $NS/shift_status.py --session $TMUX_S --set-blocks '<window>=<N>'        # open tickets this ticket blocks
python3 -I $NS/shift_status.py --session $TMUX_S --resolve '<window>'               # window id @N, exactly one or refuse
python3 -I $NS/shift_status.py --session $TMUX_S --find-session <session id>        # "@N <window>" of that session
python3 -I $NS/shift_status.py --session $TMUX_S --send '<window>=<text>'           # raw keys + Enter; refuses busy or split
python3 -I $NS/shift_status.py --whoami                                             # session id of this pane
python3 -I $NS/quota_budget.py --key <token> [--start --until HH:MM --share F | --end]
python3 -I $NS/queue_order.py <search file>... --busy PV-690,PV-711                 # comma list
```

Target windows by id (`@N`): ids never shift and never repeat, indexes shift after every kill. The `--set-*` and
`--resolve` commands refuse unless exactly one window has that exact name, so a typo can never land on your own window.

The project's window tools do the tmux work. pops-vet-oracle: `ψ/tools/open-window.sh`, `hey-window.sh`,
`compact-window.sh`, `pane-state.py`. Without them: `maw wake <target> --task <slug>` bare, then `maw hey` with the
brief's path (a long `--prompt` strands the shell at `quote>`). Read a window with `maw peek <session>:<index> --lines
N` (read-only), never with hey. pops-vet-oracle's `hey-window.sh` refuses any message to a PM window unless the first
argument after the name is `--un-said "<Un's words, date time>"` (or the text starts with ด่วน); messages from the PM to
ticket windows need nothing.

## Window states

| `@ns_state` | Meaning | Counts toward max |
|---|---|---|
| `working` | ticket in progress | yes |
| `ready` | ready to ship, waiting for Un's `!` lines; the window stays open | no |
| `blocked` | needs Un, or another window first | no |
| `paused` | paused by the PM for quota | no |
| unset | not managed (PM windows, older windows nobody works in) | no |

`@ns_blocks` holds how many open tickets the window's ticket blocks. `shift_status.py` uses it to name the window to
pause (fewest, newest first) and the order to resume (most first).

## Night log

`night.md` in the project's evidence area (pops-vet-oracle: `ψ/learn/pops/vet/<YYYY-MM-DD>/<pm>-overnight/`). The header
holds everything needed to continue after a compaction; rewrite a line when its value changes:

```
token: <key> · tmux: <session> · PM: <window> · started <HH:MM>
settings: sprint <names> · batch <n> · max <n> · until <HH:MM> · compact <n> · share <f>
goal: <path>
queue: <file>... · refreshed <HH:MM> · startable <n>
cron: tick <id> · morning <id>
```

Then one row per event: `| HH:MM | open / ready / blocked / paused / resumed / compact / decision / close / incident |
window | ticket | detail |`. Detail: open = brief path and blocks; compact = size before; decision = topic, choice,
reason, options not chosen; close = report and rrr commits and session id; incident = what refused or broke. The morning
report is built from these rows.

## Start (once)

1. Read `date`, `TMUX_S`, your window name, and the token new windows will get: `maw token current` run in the repo
   where the project tool opens windows (pops-vet-oracle: that repo). When Un named another token, run `maw token use
   <K>` there first (his word allows it) and log it; windows already running keep their token, and so does yours.
   Create `night.md` with its header.
2. `quota_budget.py --key K --start --until <end> --share <share>`:
   - exit 0, "first batch: allowed": go on.
   - exit 2, "refused: a shift ... runs until": this night already started; see Route.
   - exit 2 about `--until`: fix the value (24-hour `HH:MM`) and run it again.
   - exit 10, OVER: go on, but open no first batch; the first tick decides.
   - exit 12, UNKNOWN: open nothing, tell Un now while he may still be awake, stop.
3. Windows that already exist: a ticket window still in progress gets `working`, one waiting for Un's lines `ready`,
   one waiting for a decision `blocked`; PM windows stay unset. Set `--set-blocks` for each whose ticket is in the queue.
4. Queue: a Haiku agent (Rule 9) runs the project's Jira MCP search `project = <KEY> AND sprint in openSprints() ORDER BY
   Rank` (or Un's sprint) with fields `summary,status,issuelinks`, every page (the saved issues must equal `total`), and
   reports only the saved result file(s) and the active sprint name(s). The whole sprint, not a subset: a ticket's
   transitive blocking count only sees tickets that are in the files. Then `queue_order.py <file>... --busy <keys with
   a window>`, and the `queue:` header line.
5. Goal file: fill `templates/goal.md` into the project's handoff folder (pops-vet-oracle:
   `ψ/inbox/handoff/<YYYY-MM-DD_HH-MM>_<pm>-to-all-windows_night-shift.md`) with Un's words and time, the settings, the
   token, your window name, and the project's standing window-rules files. `git add -- <path> && git commit -m "<message>"
   -- <path>`; the message ends with the house signature line (Rule 8).
6. First batch, only after exit 0: from the top of the startable list take up to `batch` tickets, skipping one whose
   service repo another `working` window owns (one window per repo unless the project rules say how to stack branches).
   For each: a brief from `templates/brief.md`, open the window with the project tool, `--set-state '<w>=working'`,
   `--set-blocks '<w>=<blocks_total>'`, an `open` row. After the first window's first turn, compare the weekly reset in
   its status line with the 7d reset `quota_budget.py` prints for K: a different reset means it runs on another account
   (the status line's token label can lie). Then open nothing more, log an incident, and fix the repo's token first.
7. Heartbeat: load the tools (ToolSearch `select:CronCreate,CronDelete,CronList`) and create
   - recurring `7,27,47 * * * *`, prompt: `night-shift tick · ทำตามหัวข้อ Tick ของ /night-shift (ถ้าไม่เห็นหัวข้อนั้นใน context แล้ว ให้เรียก /night-shift tick)`
   - one-shot two minutes before the end, prompt: `night-shift morning · ทำตามหัวข้อ Morning ของ /night-shift`

   Write both job IDs into the `cron:` header line. The jobs live only in this session and fire only while it is idle.
8. Tell Un in three lines: sprint, first batch, tonight's allowance. End the turn. Un types nothing more; `/goal` is not
   needed.

## Tick (each heartbeat)

1. Run `shift_status.py` with Un's settings and `--queue-left <startable>`, once (it records; use `--peek` to re-check).
2. Handle its `screens` lines first (next section).
3. Compaction: each "compact now" window gets the project's compact tool (pops-vet-oracle:
   `bash ψ/tools/compact-window.sh "<name>"`); "compact at next idle" waits for the next tick. A `working` window that
   stays busy above 800K for two ticks gets a hey `checkpoint: เขียน state.md แล้วหยุดที่จุดจบขั้นถัดไป`, so it goes idle.
   `ready` and `blocked` windows are not compacted overnight. No tool compacts your own window: keep your turns short and
   your state in `night.md`.
4. Pace, exactly as the due lines say:
   - "pause W": hey W `PAUSE`, then `--set-state 'W=paused'`, a `paused` row.
   - "resume first: W": hey W `RESUME`, then `--set-state 'W=working'`, a `resumed` row.
   - "open up to N": open at most N (Start step 6). "open none": open none.
5. "NO CLAUDE" on a managed window: read its pane (`--resolve` gives the id, then `tmux capture-pane -p -t <id> | tail
   -20`). At a shell prompt with a last session id: `--send '<w>=claude --resume <id>'` and an incident row; otherwise
   `--set-state '<w>=blocked'` and put it on the morning list.
6. Refresh the queue every 2 h, or when a ticket became Done. A waiting ticket whose only open blockers are READY may
   start stacked on the blocker's branch when the project allows it (pops-vet-oracle: branch from the blocker's head,
   merge after it); say so in its brief.
7. A tool that refuses (compact, hey, open) is retried next tick; log it once as an incident.
8. Write this tick's event rows.
9. End the turn with one line on your own screen, so Un sees which windows need him: `ต้องการ Un: <window: เรื่อง>, ...`
   or `ต้องการ Un: ไม่มี`.

## Screens (Un's rules 3-6)

Windows do not message you or each other. A window that needs something writes a file and ends its turn with one last
line, then waits: `รอ PM: <เรื่อง> · <path>`, `รอ Un: <เรื่อง> · <path>`, `READY <ใบ> · <path> · รอ Un`, or
`BLOCKED <ใบ> · <เหตุ> · <path>`. Each tick `shift_status.py` reads the screens of idle managed windows read-only and
lists these lines. Look closer with `maw peek <session>:<index> --lines 40`. Never check on a window with hey.

| Screen line | Action |
|---|---|
| `รอ PM:` a question or decision | Decide by the policy below, type the answer into that window with the project's hey tool (PM to window is how you answer), a `decision` row. |
| `รอ PM:` `!` lines to review (push, tag, release, dev block) | Review the file; answer PASS or what to fix; note the PASS in the log. Un runs them in the morning. |
| `รอ Un:` | Only Un can do it. `--set-state 'W=blocked'` when the window cannot go on; add it to "ต้องการ Un" and the morning report. |
| `READY <ใบ>` | Check the file against `templates/ready.md`: every `!` line has your PASS (if not, review now), the codex review is APPROVE or a labelled FALLBACK. Then `--set-state 'W=ready'` and a `ready` row. Never kill it. A FALLBACK review stays ready but is flagged in the morning report. |
| `BLOCKED <ใบ>` | Decide if the policy allows; otherwise `--set-state 'W=blocked'`, "ต้องการ Un" and the morning list. |
| idle 30+ min with no marker | `maw peek` it. A background codex run is fine. A window that just stopped gets one hey: `ทำขั้นต่อไปตาม state.md หรือจบ turn ด้วยบรรทัด รอ PM / รอ Un`. |
| hey `rrr เสร็จ พร้อมปิด` (after Un ordered `/close-window`) | Follow the PM part of `/close-window`. |

A window reports to you only when Un sends it to report (`/close-window`). Never send `/close-window` on your own; send
it only when Un asks.

## Decision policy

Un's standing words: "ถ้าแต่ละ ticket มีคำถามหรือต้องการตัดสินใจ ก็เหมือนเดิมนายตัดสินใจ base on design concept ของเรา
หรือ ไม่ confilct กับ architecture ที่ออกแบบไว้ optimal/effisiency และ make seanse and practical solution ที่สุด ได้เลย ...
คืนนี้ไม่ต้องรอผมตัดสินใจ นาย discuss กับ agent แต่ละ windows ของแต่ละ ticket ได้เลย"

- Decide from the project's design documents, ADRs and earlier decisions: the option that fits the architecture and is
  efficient, sensible and practical. Log it; Un may reverse any decision in the morning.
- Still Un's, never tonight: push, merge, tag, release, deleting a worktree or branch, anything on a shared or
  production environment, anything irreversible. Windows prepare them as `!` lines, you review, Un runs them. The
  project's standing rules may narrow this further; follow them.

## Pace and quota

- Un's formulas: hourly budget = (100 - used 5h) / hours to the 5h reset; daily budget = (100 - used 7d) / days to the 7d
  reset. Tonight may spend one day's budget x share, spread evenly to the end time. If only nights use the token, that
  reaches 100% exactly at the reset, never earlier.
- A token with no 5h window has no natural brake (2 Dec: 9th went from 6% to 59% in one night). The pace rule is the brake.
- UNDER opens up to `batch` (paused windows resume first); ON opens only to replace windows that left `working`; OVER
  opens none; UNKNOWN opens none (magpie: a failed read means unknown, never 0%). Less than 45 min before the end, nothing
  opens.
- "another account may be writing this key": a session with this token's name runs on a different account. Open nothing,
  find that window by its weekly reset time in its status line, and log an incident.
- "quota state not refreshed for 45+ min while windows work": the token's files stopped moving although windows run, so
  the new windows are probably on another token. Check one window's weekly reset as in Start step 6.
- A window that rolled over (e.g. a token whose week resets at 00:00) counts as 0% until a session on that token
  refreshes its files; real numbers take over at the next tick. A week that resets during the night rebases tonight's
  allowance at the reset; before it, the allowance is capped at what is left of the old week.
- A capped account makes windows wait; they continue by themselves after the reset. Do not kill them.
- Codex: codex-wp holds the fleet at 3 runs (exit 11 = wait and retry) and paces Codex itself (HOLD or UNAVAILABLE ->
  Sonnet FALLBACK, labelled).

## Morning (the one-shot job, or earlier when the queue is empty and nothing is `working`)

1. `quota_budget.py --key K --end` (the shift file is kept, dated), then CronDelete both jobs.
2. Write `morning.md` from `templates/morning.md` and the `night.md` rows; `git add -- <path> && git commit ... -- <path>`.
3. Show Un sections ก and ข in your window; he reads it when he wakes.
4. Leave every window as it is. A `ready` window waits for Un's lines; when its work is over, it runs `/close-window`
   (Un types it there, or asks you and you send it).

## Red flags

| Thought | Reality |
|---|---|
| "This window is ready to ship, kill it to free a slot" | Parked windows do not count. Killing them cost eight `claude --resume` sessions on the morning of 2 Dec. |
| "I'll write /goal in my message" | `/goal` runs only when Un types it at the start of a message. Mid-sentence it is plain text. The cron jobs keep you going. |
| "I lost the thread after a compaction, run Start again" | Route: the live shift file refuses a second start. Read the `night.md` header and tick. |
| "The 5h cap will stop us if we overspend" | A 7d-only token has no 5h cap. |
| "Quota UNKNOWN, probably fine" | Unknown opens nothing. |
| "Load is high, one more window is fine" | 04:35 on 2 Dec: load 468 on 8 CPUs, 70 MB free. Trust the machine gate in `shift_status.py`. |
| "tmux set-option -t \"$S:$idx\" ..." | An empty index targets the current window, often yours. Use `--set-state`, which refuses unless exactly one match. |
| "Send /close-window through hey-window" | A prefixed message is plain text. Send raw keys into an idle one-pane window (see `/close-window`), and only when Un asks. |
| "I'll hey the window to see how it's going" | Peek, never hey, to check (Un's rule 5). The screen line tells you what it waits for. |
| "The window sent READY by hey, fine" | Handle it, but windows leave a screen line and wait; they report to you only when Un sends `/close-window`. |
