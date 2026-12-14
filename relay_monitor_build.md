# Build: Relay Monitor (a small read-only window)

Please build this small tool, and nothing else. It is **not** part of Armitage: don't open, change or run anything in the Armitage project.

## What it is

A small desktop window that watches the relay folder and shows, for each session, the latest message in each direction and whether it has been read. It only reads. It never writes to the relay, never runs git commands, and never starts or messages any session.

## Where

- **Tool folder (create it):** `C:\Users\Squanch\Documents\jkw_antigrav_cli_workarea\Test_Project\factory_tools\relay_monitor\`
- **Folder it watches (read-only):** `C:\Users\Squanch\Documents\jkw_antigrav_cli_workarea\Test_Project\Antigravity_Phases\_relay\`

## Rules

- **Python standard library only:** `tkinter`, `pathlib`, `os`, `json`, `unittest`. No pip installs and no virtual environment. Use the system Python, and check first that it has tkinter.
- **Read only:** open relay files for reading, and nothing else. Don't use a shell to delete, move or rename anything.
- Run `git init` in the tool folder only, and commit the finished tool there. That repository has no remote. Never run git anywhere else.

## How the relay is laid out (for reading)

- Each session is a subfolder of `_relay\` that contains a `to_architect\` folder, a `to_builder\` folder, or both (for example `_p18_session`, `_clickthrough_sim_session`). Skip `_to_delete` and any folder without those subfolders. Find sessions fresh on every check, so new ones appear by themselves.
- Message files are named `NNNN_<from>_to_<to>_YYYY-MM-DD.md`. The message number is the first 4 digits.
- Each file starts with a header of `key: value` lines, ending at the first blank line. Read only the `status:` line (`new`, `read` or `done`), and read only the header, never the whole file. If a header is missing or broken, show `?`. Never crash.

## The window

- **Top bar:**
  - a dot that blinks on each check, so I can see it's running
  - "Last check: HH:MM:SS"
  - an interval box (5 seconds to 10 minutes, default 30 seconds), changeable while it runs and saved in `settings.json` in the tool folder
  - a "Check now" button
- **One row per session found.** For each of its two folders (`to_architect`, `to_builder`):
  - the latest message's number
  - its received date and time: the file's **creation** time on Windows (not its modified time, which changes when a status is updated)
  - its status
  - how many messages in that folder are `new`
- **Highlight:** any `to_architect` folder with a `new` message.
- **Notification:**
  - When a check finds a `new` message in any `to_architect` folder that it hasn't announced before, show a small always-on-top popup ("New stop report: `_p18_session` #0007, 00:41") and ring the system bell.
  - Announce each message once.
  - On the first check after starting, don't announce messages that were already there. Just show them in the table.
- The window is small, stays usable at its smallest size, and doesn't steal focus except for the popup.

## Starting it

- `relay_monitor.bat` starts it with `pythonw`, so no console window stays open.
- A short `README.md`: what it does, how to start it, and how to put a shortcut in the Windows Startup folder if I want it to start at login. Don't add the shortcut yourself.

## Tests

A few `unittest` tests on temporary folders, not the real relay:
- reading the header (good, missing, broken)
- picking the latest message
- counting `new` messages
- finding sessions (skipping `_to_delete`)
- announcing each new message once

Run them and show me the result.

## When done

- Show me: the test results, a screenshot or description of the window running against the real relay, and the exact command to start it.
- Commit in the tool folder's own repository.
- Stop. No extras: no phone notifications, no buttons that act on sessions, no editing of messages. Those are for later, if ever.
