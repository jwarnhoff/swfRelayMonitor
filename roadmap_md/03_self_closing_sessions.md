# Change request: Relay Monitor, Start runs the session to completion and closes it

Please make this change to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c self-closing` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests. The Start button from `relay_monitor_start_button.md` and the `.env` settings from `02_env_and_relative_paths.md` already exist.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules:
- Python standard library only.
- The tool never writes to the relay folder, and never runs git. The only git you run is your own commits in this folder, on your branch.
- Don't open or change anything outside this folder.

## Why

Today, Start opens an interactive terminal that stays open after the work is done, so the session never closes by itself. Instead, each Start should run the builder for one round of work and end on its own.

## The change

**1. How Start launches**

Run the session in print mode, so it ends when its work is done:
```
claude -p --resume <session_name> --permission-mode <mode> "check your relay inbox"
```
- Working folder: `work_folder` from the session's `STATE.md`, as now.
- `<mode>` comes from a new `.env` key, `CLAUDE_PERMISSION_MODE`, default `acceptEdits`. Allow only `default`, `acceptEdits` or `plan`. Any other value, including `bypassPermissions`, disables the Start button, with a tooltip explaining why. Add the key, with a comment, to `.env.example`.
- Never pass `--dangerously-skip-permissions` or any other flag.
- Build the command as an argument list, never a shell string.
- **No console window:** start the process hidden, and send its output (stdout and stderr) to a log file: `logs/<session_name>_<YYYY-MM-DD_HHMMSS>.txt` in the tool's folder. Add `logs/` to `.gitignore`.
- Keep appending one line per launch to `launch_log.txt`, now also with the log file's name.

**2. What the row shows**

Add a "run" column per session:
- `running 12m` while the process launched for it is still going (minutes, updated each check)
- `done 14:32` when it exited with code 0
- `failed 14:32 (exit N)` for any other exit code, in a warning color

A finished state stays until the next Start on that row. While a run is going, Start is disabled for that row.

**3. Two small buttons per row**
- **Log:** opens the latest log file for that session in the system's default text viewer. It's enabled once a log exists.
- **Stop:** only while a run is going. It shows a confirmation ("Stop `<session_name>`? It may be in the middle of a change. Its work so far is saved in the session, but an unfinished edit may be left half-done."). On Yes, it ends the process and the row shows `stopped 14:32`.

**4. The confirmation on Start**

Update the Start confirmation text: "Run `<session_name>` in `<work_folder>` until it finishes? It runs without asking you about file edits (mode: `<mode>`). Commands on its ask list are refused instead of asked. Make sure this session isn't open anywhere else (Antigravity or a terminal)."

**5. README**

Explain print mode in a few lines:
- the session runs one round and closes itself
- where the logs are
- what `CLAUDE_PERMISSION_MODE` does
- that commands needing approval are refused instead of asked, so check a session's settings allow its normal commands (tests, git commits on its branch)
- a one-time manual test to try first: `claude -p --resume <name> --permission-mode acceptEdits "check your relay inbox"` from the session's folder

## Tests

`unittest`, temporary folders, nothing really launched (replace the process start with a test double):
- the exact argument list, working folder and log file path
- every permission-mode value: allowed ones, a disallowed one, missing (default)
- each state in the run column: running, done, failed, stopped
- Stop ends only the process the monitor started for that row
- Log opens the newest log for that session
- no second launch while a run is going

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders in the README and `.env.example` are fine.
- Commit on your branch in small, clear commits, including this request file. Don't merge into `main`.
- Show me: the test results, the search result, and a short description of the new row and buttons.
- Stop. No other changes.
