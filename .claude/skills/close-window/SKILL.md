---
name: close-window
description: 'Use when a ticket window working under a PM or coordinator has finished (the ticket is Done, handed off or dropped) and should report to the PM, run its retrospective and be closed - "/close-window", "ปิดหน้าต่าง", "รายงาน PM และ rrr เพื่อจบงาน", "จบงานใบนี้". Also when a PM receives "rrr เสร็จ พร้อมปิด" from a window and has to record and kill it, or wants to start the close in a window.'
argument-hint: "[Un's words that asked for the close, with the time]"
---

# /close-window

Two halves. The ticket window runs its retrospective and reports; the PM checks, records and kills the window. A window
never closes itself.

Words that started this close: $ARGUMENTS

```bash
NS=~/.claude/skills/night-shift/scripts
```

## Part 1: in the ticket window

Run it only when Un sent this window to report (Un's rule 6): he typed `/close-window` here, or asked the PM, who typed
it with his words. Never start the report on your own. The work must be over: the ticket is Done, handed to someone
else, or dropped by decision. If Un still has push, merge, tag, release or dev lines to run, the window is not
finished: leave the READY line of `/night-shift` and wait. Clean-up lines (delete a worktree or branch after the merge) do not hold the close; they go into
the report for Un.

1. Collect: your window name, the PM window and your evidence folder (start brief's "จาก" line, or `state.md`), your
   session id (`python3 -I $NS/shift_status.py --whoami`), and the words that asked for this close: the text above when
   the PM passed Un's words, otherwise `/close-window (Un พิมพ์ในหน้าต่างนี้), <date time from date>`.
2. Retrospective first: `/rrr` (Skill `rrr`). Commit the files it reports writing, and only those, because the checkout
   is shared: `git add -- <paths> && git commit -m "<message>" -- <paths>`. Never `git add -A`. The message ends with the
   house signature line for your oracle and model (Rule 8).
3. Close report: fill `templates/report.md` (in this skill's folder), with the rrr commit, into the oracle repo's outbox
   using the project's name pattern, e.g. `ψ/outbox/2026-12-03_11-12_690-to-786-pm_close.md` (local date and time of
   writing, ticket number, PM number). Commit it the same way.
4. Tell the PM with the project's hey tool. pops-vet-oracle, where a PM window refuses messages without Un's words:
   `bash ψ/tools/hey-window.sh "<PM window>" --un-said "<the words from step 1>" "<window> · rrr เสร็จ พร้อมปิด · report <path> (<commit7>) · rrr <commit7> · session <id>"`.
   Do not end the message with `:<word>`.
5. Stop. Start nothing new and do not close the window.

## Part 2: the PM receives "rrr เสร็จ พร้อมปิด"

1. Check: both commits exist (`git -C <oracle repo> show --stat <commit>`), the report has every section, and nothing the
   window owns is left uncommitted that matters. When unsure, ask the window first: it is still alive.
2. Find the window by the session id in the message, not by its name (two windows can share a name):
   `python3 -I $NS/shift_status.py --session <tmux session> --find-session <session id>` prints `@N <window>`. The name
   must match the message. Exit 2 means no live window runs that session: record that, kill nothing.
3. `tmux kill-window -t @N` (a window id never shifts or repeats, unlike an index).
4. Record a `close` row in the night log (or the PM's own log): time, window, ticket, result, report commit, rrr commit,
   session id, and "killed" or why not.
5. Copy the report's clean-up lines and "เหลืออะไร ให้ใคร" into section ช of the next morning report.
6. The next `shift_status.py` run counts the freed slot (a closed `working` window counts as one that left).

## Starting the close from the PM

Only when Un asks for it (rule 6); never on your own. A hey message carries a prefix, so `/close-window` inside it is
plain text, not a command. Type it as raw keys, with Un's words as the argument so the window can quote them to the PM:

```bash
python3 -I $NS/shift_status.py --session <tmux session> --send '<window>=/close-window <คำของ Un>, <เวลา>'
```

`--send` refuses unless exactly one window has that name, it has one pane, and its Claude is idle. It cannot see text
typed into the box but not sent: in pops-vet-oracle check `python3 -I ψ/tools/pane-state.py "<tmux session>:<index>"
--send-ok` first (that check alone passes a busy pane, so both are needed).

## Common mistakes

| Mistake | Instead |
|---|---|
| Running it while Un's push or release lines are pending | READY report, wait; close after the lines ran and the window finished its steps. |
| Report first, rrr after | rrr first, so the report can carry the rrr commit. |
| `git commit -- <new file>` without `git add` | `git add -- <paths>` first; a new file is unknown to git. |
| `git add -A` in the shared oracle checkout | Only your own paths. |
| hey to the PM without `--un-said` (pops-vet-oracle) | The tool refuses; quote the words from step 1. |
| Guessing the session id from the newest `.jsonl` | `shift_status.py --whoami`: many windows share one project folder. |
| PM kills by name or by an index read earlier | `--find-session` gives the window id; kill that id. |
| PM sends `/close-window` with `tmux send-keys -t "$S:$idx"` | An empty index lands on the current window, often the PM's own. Use `--send`. |
| Window closes itself after rrr | Stop and wait; the PM checks first. |
