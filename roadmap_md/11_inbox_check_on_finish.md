# Change request: Relay Monitor, check the inbox before a session closes

Please make this change to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c inbox-check` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests. Pay attention to `stop_hook.py` (its auto-answer nudge and loop guard), `hook_settings` and `PROMPT` in `relay_launch.py`, and `session_window.ps1`.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules: Python standard library only. Never run git except your own commits in this folder, on your branch. No new write powers: the hook only **reads** the relay. The session itself marks messages `read` and `done`, as the relay's `ROUTING.md` says; the hook never changes a message. Don't open or change anything outside this folder.

## Why

When the architect writes to a session while it's mid-run, the message waits in the session's `to_builder/` folder. The session finishes its current work, ends with the finished line, and the window closes without seeing it. That has happened twice, and each time the owner had to press Start again. Request 10 added a rule to the start message asking sessions to check their inbox before finishing. This change makes it certain, using the Stop hook that already runs at the end of every turn.

## The change

**1. The hook knows the session's inbox.** `hook_settings` passes the full path of the session's `to_builder/` folder to `stop_hook.py`, as one more argument, alongside the existing log file, close file and auto-answer flag. Update `stop_hook.py`'s argument handling to match. Keep it backward compatible: with no inbox argument, behave exactly as today.

**2. When a turn ends with the finished line** (`DONE_LINE`), and only then, before writing the close file:
- Read the header of every `.md` file in that `to_builder/` folder (up to the first blank line, as the monitor already does). Collect the files whose `status:` is `new`.
- Leave out any file this run has already been nudged about. Keep the names in a small file next to the run's close file, like the auto-answer counter, and remove it with the close file.
- **If any are left,** don't write the close file. Tell Claude Code to keep the session working (the same `decision: "block"` output the auto-answer nudge uses), with this reason:
  > A new message arrived in your inbox while you were working: <file names>. Read it and act on it, marking it read and done as your project rules say, then finish as usual with the finished line.
- **Cap:** at most 3 inbox nudges per run, counted separately from the auto-answer nudges. After the cap, or when nothing new is left, close as today.
- Write each nudge to the run's log as one line: "inbox nudge 1 of 3: <file names>".

**3. Never mid-run.** Without the finished line, the inbox isn't checked: the existing auto-answer behaviour applies unchanged. So a session is never interrupted halfway through a stage.

**4. If the inbox can't be read** (a missing folder, a file that can't be opened), don't nudge. Close as today, and write one line to the log saying why. It's safer to close than to loop.

**5. README:** add a short "Messages that arrive during a run" section: the hook checks the inbox when the session says it's finished, points it to new messages, gives each message one nudge, caps nudges at 3 per run, and never changes a message itself.

## Tests

`unittest`, temporary folders:
- A finished turn with one `new` message: a nudge naming it, the right output format, and no close file.
- The same message on the next finished turn (still `new`): no second nudge for it, so the window closes.
- Two new messages arriving at different times: one nudge each.
- The cap: a fourth nudge doesn't happen.
- `read` and `done` messages are ignored.
- No finished line: no inbox check.
- A missing or unreadable inbox: no nudge, a close, and a log line.
- No inbox argument (the old form): exactly today's behaviour.
- The auto-answer and inbox counts are kept separately.
- The hook never changes any file in the relay. Compare the files' bytes before and after.

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders are fine.
- Commit on `inbox-check` in small, clear commits, including this request file. Don't merge into `main`.
- Show me: the test results, and the exact text a session sees when it's nudged.
- Stop. No other changes.
