# Change request: Relay Monitor, settings in .env and no hard-coded paths

Please make these changes to the existing Relay Monitor, and nothing else. Run this **after** `relay_monitor_start_button.md` is finished and committed.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current` and confirm you're on `start-button`. If not, stop and tell me. Don't switch or create branches yourself.
2. Read `README.md`, the files in `roadmap_md/`, the code and the tests.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules:
- Python standard library only. No `python-dotenv`; read `.env` with a small parser of your own.
- The tool never writes to the relay folder, and never runs git. The only git you run is your own commits in this folder, on this branch.
- Don't open or change anything outside this folder.

## The change

**1. Machine-specific settings move to `.env`**
- `.env` in the repository root holds the settings a person sets for their own machine, starting with `RELAY_DIR` (the relay folder).
- Add `.env` to `.gitignore`. Commit a `.env.example` with every key, a placeholder value and a one-line comment for each.
- Parser rules:
  - `KEY=VALUE` lines
  - `#` comments and blank lines ignored
  - optional quotes around the value removed
  - surrounding spaces trimmed
  - an unknown key is ignored, not an error
- A real environment variable with the same name takes priority over `.env`.
- `RELAY_DIR` may be absolute or relative. A relative path is resolved against the **repository root**, not the folder the tool was started from.
- If `RELAY_DIR` is missing or the folder doesn't exist, the window shows a clear message saying to copy `.env.example` to `.env` and set `RELAY_DIR`. It doesn't crash.
- Remove `relay_dir` from `settings.json` and `settings.example.json`. `settings.json` stays only for what the window saves itself (check interval, quiet hours), and stays git-ignored. If an old `settings.json` still has `relay_dir`, ignore it.

**2. No hard-coded paths anywhere**
- Every file the tool uses itself (`.env`, `settings.json`, `launch_log.txt`) is found relative to the script's own folder (`Path(__file__).resolve().parent`), never the current working directory.
- `relay_monitor.bat` finds the script by its own location (`%~dp0`), so it works from anywhere and after the folder is moved.
- `work_folder` values read from a session's `STATE.md` are data, not code. They stay as written.

**3. README**
Add a short "Setup" section:
1. Copy `.env.example` to `.env`, with the exact commands for PowerShell (`Copy-Item .env.example .env`) and for macOS/Linux (`cp .env.example .env`).
2. Open `.env` and set `RELAY_DIR`, with an absolute and a relative example using placeholder paths.
3. Start the tool.

Also note that `.env` is never committed, and that `settings.json` is created by the tool.

## Tests

`unittest`, temporary folders:
- the `.env` parser (comments, blank lines, quotes, spaces, unknown keys)
- an environment variable overriding `.env`
- a relative `RELAY_DIR` resolved against the repository root, even when the current folder is somewhere else
- missing `.env`, and a missing or nonexistent `RELAY_DIR`
- an old `settings.json` containing `relay_dir` being ignored

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths (drive letters such as `C:\`, `/Users/`, `/home/`) and personal names. Report what you find. Placeholder examples in the README and `.env.example` are fine; anything else must go.
- Commit on `start-button` in small, clear commits, including this request file in `roadmap_md/`. Don't merge into `main`.
- Show me: the test results, the search result, and the new Setup section.
- Stop. No other changes.
