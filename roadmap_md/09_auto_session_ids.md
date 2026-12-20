# Change request: Relay Monitor, New session creates the Claude session itself

Please make this change to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c auto-session-ids` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests. Pay attention to `create_session` in `relay_create.py`, `build_command` and `architect_command` in `relay_launch.py`, `session_window.ps1`, and `NewSessionDialog` in `relay_dialogs.py`.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules: Python standard library only. Never run git except your own commits in this folder, on your branch. No new write powers: New session still only creates a new session folder. Don't open or change anything outside this folder.

## Why

Today a Claude session has to be started by hand in its work folder, then named, and its ID copied into New session, before Start can work. Instead, New session should set everything up, and the first Start should create the Claude session in its work folder. The Architect button already works this way (`architect_command`): reuse that approach, and don't write a second version of it.

## The change

**1. New session generates the ID.**
- In `NewSessionDialog`, "Session name or ID" becomes **optional**, with the hint: "Leave empty for a new Claude session. Fill in only to connect a session that already exists."
- When it's empty, generate one with `uuid.uuid4()`. `STATE.md` is written as now: `session_name: <uuid>` and `work_folder: <folder>`.
- When it's filled in, behave as today (an existing session).

**2. The monitor remembers which sessions it has created.**
- Keep a git-ignored file in the tool's folder, `sessions_started.json`: a list of session IDs that have been started at least once. It's the monitor's own file, not the relay's.
- Add each generated UUID to it as "not started yet". A filled-in (existing) session counts as started.
- Never store this in `STATE.md`: builders rewrite that file.

**3. The first Start creates the session; later Starts resume it.**
- Not started yet: launch with `--session-id <uuid> -n <session folder name>`, plus the same mode, auto-answer, settings and start message as now.
- Started: `--resume <uuid>`, as today.
- After a launch that creates a session, mark it started. Reuse `architect_command`'s new-or-resume logic, by sharing a helper.
- Update `session_window.ps1` so it can launch either way: pass the full set of Claude arguments in, rather than hard-coding `--resume`.

**4. The start message tells a session where its rules are.**
- At the start of the message (for every Start, new or resumed), add: `First read <relay>\ROUTING.md and your <relay>\<session folder>\STATE.md.`, with the full paths of the current project's relay and that session's folder.
- No double quotes in the message: PowerShell would lose them.
- This replaces each project needing its own `CLAUDE.md` line pointing to the rules.

**5. An expired session gets a clear way out.**
- Claude Code removes old sessions after a retention period (30 days by default). If a resume fails because the conversation no longer exists, the session window shows "This session no longer exists" and waits for a key, as for other errors.
- The row shows `Failed`. The pre-flight panel then offers **Start fresh**: after a confirmation, it generates a new UUID, writes it into `STATE.md`'s `session_name:` line (changing only that line, nothing else in the file), and marks it not started.
- This is the one place the monitor changes an existing relay file. It's limited to that one line, after a confirmation, and only from this button.

**6. README.** Update "Adding a session":
1. Click New session, and fill in the folder name and work folder (leave the session ID empty).
2. Give the architect the Who's who line.
3. When the architect sends work, press Start. The first Start creates the session.

Also add a note about raising `cleanupPeriodDays` in `~/.claude/settings.json` (for example to 90) for sessions that sit idle for long periods.

## Tests

`unittest`, temporary folders, nothing really launched:
- New session with an empty ID: a valid UUID in `STATE.md`, recorded as not started. With an ID filled in: as today, counted as started.
- The first Start's arguments use `--session-id <uuid> -n <folder>`; the next uses `--resume <uuid>`. After the first, the ID is marked started.
- The start message contains the full paths of `ROUTING.md` and that session's `STATE.md`, and no double quotes.
- Start fresh: a new UUID; only the `session_name:` line changed, the rest of `STATE.md` byte-for-byte the same; marked not started.
- `sessions_started.json` missing or broken: treat every session as started (resume). That's the safe default for the existing sessions.
- `session_window.ps1` receives the arguments it's given. Check the argument list Python builds.

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders are fine.
- Commit on `auto-session-ids` in small, clear commits, including this request file. Don't merge into `main`.
- Show me: the test results, and a short walk-through of adding a brand-new session from New session to its first Start.
- Stop. No other changes.
