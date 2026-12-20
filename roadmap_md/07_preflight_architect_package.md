# Change request: Relay Monitor, pre-flight panel, job states, architect launch and packaging

Please make these changes to the existing Relay Monitor, and nothing else. Background and reasons are in `software_factory_relay_brief.md` in this folder. This request is the part of that brief we're building now; the brief's other parts are listed under "Not in this request".

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c preflight` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/` (including the brief), the code and the tests.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules:
- Python standard library only.
- The tool never runs git commands. Reading files inside a `.git` folder or `.git` file (to show a branch name) is allowed; running `git` is not. The only git you run is your own commits in this folder, on your branch.
- No new write powers. The existing three create-only actions (New relay, New session, the `.gitignore` line) stay as they are.
- Don't open or change anything outside this folder.

## Part 1: remove the Start pop-up, add a pre-flight panel

- **Remove the confirmation dialog shown when Start is clicked.** Start launches straight away.
- **Keep** the confirmations for Stop, New relay, New session and the `.gitignore` line. Those either end a process or write files.
- **Add a pre-flight panel** below the table, showing the **selected** row (click a row to select it; select the first row with a waiting job by default):
  - **Job:** the latest `new` message in that session's `to_builder/`: its number, `from`, `sent`, `type` and `re` header lines, then the first 20 lines of its body (read-only, scrollable). If there's no `new` message, say "Nothing waiting".
  - **Where:** the session's `work_folder` from `STATE.md`, and the **branch** checked out there. Read it without running git:
    - if `<work_folder>/.git` is a folder, read `.git/HEAD`
    - if it's a file (a worktree), it contains `gitdir: <path>`; read `<path>/HEAD`
    - `ref: refs/heads/<name>` gives the branch name; otherwise show `detached <first 8 characters>`
    - if neither exists, show "not a git folder"
  - **Tools:** if the message header has a `tools:` line, show it; otherwise leave this out.
  - **Mode:** the permission mode Start will use.
  - **Reminder,** in muted text: "Make sure this session isn't open anywhere else (your editor or another terminal)." This replaces the warning the pop-up used to give.
- The Start button stays on the row, with the same enabling rules as now.

## Part 2: job state names

Rename the run column's states to the render-farm names:
- `Suspended`: a `new` message is waiting in `to_builder/` and nothing is running
- `Running 12m`: the session's window is open (as "running" today)
- `Complete 14:32`: finished cleanly
- `Failed 14:32`: ended with an error, in the warning color
- `Stopped 14:32`: ended with the Stop button

The column is blank when none of these apply. Update the README and tests to match. The behaviour doesn't change, only the names.

## Part 3: launch the architect (optional, per project)

For projects whose architect is a Claude Code session. A project whose architect is a desktop chat simply doesn't use this.

- **New optional fields** per project in `projects.json` (update `projects.example.json`):
  - `architect_session_id`: a UUID
  - `architect_name`: default `<project name>-architect`
  - `architect_prompt_file`: optional path to a text file of standing instructions
  - `architect_mode`: one of `default`, `acceptEdits`, `plan`, `auto`; default `default`
  - `architect_started`: true or false
- **An "Architect" button** in the top bar, enabled when the current project has a `repo_dir` that exists:
  - **If the project has no `architect_session_id`:** a small dialog offers "Set up architect". It generates a new UUID (`uuid.uuid4()`), lets me set the name, prompt file and mode, and saves them to `projects.json`. This is the monitor's own file, so no new write power is involved.
  - **First launch** (`architect_started` is false): open a **visible terminal window that stays open** (the architect is long-running and doesn't close itself; no Stop hook) in `repo_dir`, running:
    ```
    claude --session-id <uuid> -n <architect_name> --permission-mode <mode> [--append-system-prompt-file <file>]
    ```
    After it starts, set `architect_started` to true.
  - **Later launches:**
    ```
    claude --resume <uuid> --permission-mode <mode> [--append-system-prompt-file <file>]
    ```
  - **Never** use `--continue`: it reopens the most recent session in the folder, which may be a builder.
  - **Never** use `--dangerously-skip-permissions` or `bypassPermissions`. The mode is validated against the allowed list.
  - Build each command as an argument list, never a shell string. Validate the UUID format before launching.
  - If an architect window the monitor started is still open, the button says "Architect running" and is disabled.

## Part 4: an installable package (minimal)

- Add a `pyproject.toml`:
  - name `swf-relay-monitor`, version `0.1.0`
  - requires Python 3.12 or newer, no dependencies
  - the existing modules listed as `py-modules`
  - one command: `relay-monitor`, pointing to the window's entry function (add a `main()` if there isn't one)
- Supported install: **editable only**, `pip install -e .`, because the tool uses its own folder for `templates/`, `session_window.ps1`, `stop_hook.py`, `.env` and `settings.json`. Say so plainly in the README. Moving to a `src/` layout for a full install is parked; see below.
- Check by hand: `pip install -e .`, then `relay-monitor` opens the window. Note the result.

## README

- Open with a short "How it works" section using the render-farm framing from the brief: the architect is the supervisor, the relay is the job queue, builder sessions are the workers, logs and stop reports are the dailies. Include the job states.
- Add sections for the pre-flight panel, the Architect button, and installing with `pip install -e .`.

## Not in this request (parked)

- The `src/` layout and a full non-editable install
- Deadline or HQueue integration
- Auto-running any job without a click
- Parallel competing worktree branches
- Ignoring the whole relay folder in `.gitignore` (the current `_relay/*/` rule stays: the rule files are tracked on purpose)

## Tests

`unittest`, temporary folders, nothing really launched (replace the process start with a test double):
- Start launches with no dialog. Stop, New relay and New session still confirm.
- The pre-flight panel's data:
  - the latest `new` message's header fields and first 20 body lines
  - "Nothing waiting"
  - the branch read from a `.git` folder, from a worktree's `.git` file, a detached HEAD, and not a git folder
  - the `tools:` line shown or left out
- Each job state.
- The architect:
  - setup creates a valid UUID and saves it
  - the exact first-launch and resume argument lists, with and without a prompt file
  - an invalid mode or UUID refused
  - never `--continue`
  - disabled while running, and without `repo_dir`
- `pyproject.toml` parses (with `tomllib`), and the `relay-monitor` entry point exists.

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders are fine.
- Commit on `preflight` in small, clear commits, including this request file and the brief. Don't merge into `main`.
- Show me: the test results, the search result, the `pip install -e .` check, and a short description of the pre-flight panel and the Architect button.
- Stop. No other changes.
