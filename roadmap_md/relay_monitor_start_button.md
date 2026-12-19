# Change request: Relay Monitor, make it shareable and add a Start button

Please make these changes to the existing Relay Monitor, on the branch `start-button`, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current` and confirm you're on `start-button`. If not, stop and tell me. Don't switch or create branches yourself.
2. Read `relay_monitor_build.md` (the original spec), `README.md`, `relay_core.py`, `relay_monitor.py` and the tests.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules:
- Python standard library only.
- The tool never writes to the relay folder, and never runs git. The only git you run is your own commits in this folder, on this branch.
- Don't open or change anything outside this folder.

## Part 1: make it shareable (this repository will become public)

- **No personal paths in code or docs.** Remove every hard-coded path, including the Windows username. The relay folder comes from a `relay_dir` key in `settings.json`, which stays git-ignored.
  - Commit a `settings.example.json` showing the keys with placeholder values.
  - If `relay_dir` is missing or doesn't exist, the window shows a clear message saying how to set it, instead of crashing.
- **README:** rewrite it for a stranger. Cover what the tool is (a read-only window over a file-based relay between AI coding sessions), the folder layout it expects (`<relay>/<session>/to_architect/` and `to_builder/`, message headers with `status:`), how to install and start it, and the settings. Use placeholder paths like `C:\path\to\relay`.
- **Build history:** move `relay_monitor_build.md` into `docs/history/`. Replace personal paths with placeholders, and replace mentions of the private project's name with "the main project". Keep the content otherwise as written; it documents how the tool was built.
- Add an MIT `LICENSE` file, with the copyright holder "Jeffrey Warnhoff".

## Part 2: the Start button

**Purpose:** when a builder session has a new message in its `to_builder` inbox, I can click once to open that session in a terminal window with the message "check your relay inbox". I watch it and approve anything it asks. Nothing starts without my click.

**Where each session's launch details come from (read only):**
Each session folder may contain `STATE.md`, whose header (`key: value` lines up to the first blank line) includes:
- `session_name:` the Claude Code session name to resume
- `work_folder:` the folder to start it in

Read only those two fields. If `STATE.md` or either field is missing, the button is disabled, with a tooltip saying what's missing.

**The button:** a "Start" button (or clickable cell) on each session's row. It's **enabled only when all of these hold:**
- the latest `to_builder` message has `status: new`
- `session_name` matches `^[A-Za-z0-9_-]{1,64}$`
- `work_folder` exists
- no terminal the monitor started for that session is still running (track the process it launched)

**On click:**
1. Show a confirmation dialog: "Start `<session_name>` in `<work_folder>`? Make sure this session isn't open anywhere else (Antigravity or another terminal). Two windows on one session can lose messages."
2. On Yes, open a **new console window** running exactly:
   `claude --resume <session_name> "check your relay inbox"`
   with the working folder set to `work_folder`. Build the command as an argument list (for example `subprocess.Popen([...], cwd=..., creationflags=subprocess.CREATE_NEW_CONSOLE)`), never as a shell string, and keep the window open after Claude exits (for example via `cmd /k`).
3. Append one line to `launch_log.txt` in the tool folder (git-ignored): time, session name, folder.

**Never** add other flags: no `-p`, no `--dangerously-skip-permissions`, no `--permission-mode`, no `--fork-session`. One click starts at most one window. The button never writes to the relay and never runs anything else.

## Tests

`unittest`, temporary folders, nothing really launched (replace the process start with a test double):
- reading `STATE.md` (good, missing file, missing fields)
- session-name validation
- each enable/disable condition
- the exact argument list and working folder passed to the launcher
- no second launch while the first is still running
- a missing or invalid `relay_dir` setting

Run all the tests, old and new, and show me the results.

## When done

- Make sure no file in the repository contains my Windows username, personal paths or the private project's name: search all tracked files.
- Commit on `start-button` in small, clear commits. Don't merge into `main`.
- Commit this request file in `roadmap_md/` too: it's the project's record of what was asked.
- Show me: the test results, the search result, and a short description of the Start button.
- Stop. No other changes.
