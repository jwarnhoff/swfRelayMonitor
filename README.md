# Relay Monitor

A small Windows desktop window over a file-based relay between AI coding sessions.

In this kind of relay, an "architect" session and one or more "builder" sessions work together by leaving each other Markdown files in a shared folder. Relay Monitor shows, for each session, the latest message in each direction and whether it has been read. It can also open a builder session in a terminal when a message is waiting for it.

It is read-only: it never writes to the relay folder and never runs git. Nothing starts without your click.

## The folder layout it expects

```
C:\path\to\relay\
    my_session\
        STATE.md                                  (optional, for the Start button)
        to_architect\
            0001_builder_to_architect_2026-01-31.md
        to_builder\
            0001_architect_to_builder_2026-01-31.md
    another_session\
        ...
```

- A session is any subfolder with a `to_architect\` or `to_builder\` folder. `_to_delete` is skipped.
- Message file names start with a four-digit number and end in `.md`. The highest number is the latest message.
- Each message starts with a header of `key: value` lines, ending at the first blank line. The monitor uses `status:`, which is `new`, `read` or `done`:

```
from: architect
to: builder
status: new

The message itself. The monitor never reads this part.
```

## Install and start

You need Windows and Python 3.12 or newer with tkinter (the python.org installer includes it). There are no packages to install. The Start button also needs [Claude Code](https://claude.com/claude-code), with `claude` on your PATH.

1. Download or clone this repository.
2. Copy `settings.example.json` to `settings.json`.
3. In `settings.json`, set `relay_dir` to your relay folder. Write each backslash twice: `"C:\\path\\to\\relay"`.
4. Double-click `relay_monitor.bat`.

If `relay_dir` is missing or the folder doesn't exist, the window says so. It reads the setting again on every check, so you don't need to restart.

To start it at login, press `Win+R`, open `shell:startup`, and put a shortcut to `relay_monitor.bat` there.

## Settings

`settings.json` is git-ignored, so your paths stay on your machine.

| Key | Meaning | Default |
|---|---|---|
| `relay_dir` | The relay folder to watch | none, must be set |
| `interval_seconds` | Seconds between checks, 5 to 600 | 30 |
| `quiet_hours` | Hours before a session counts as quiet, 1 to 24 | 3 |

You can also change the last two in the window's top bar.

## What the window shows

For each session's `to_architect` and `to_builder` folder:

- the latest message's number
- when it was received (the file's creation time)
- its status, or `?` if the header is missing or broken
- how many messages in the folder are `new`

A row is highlighted when its `to_architect` folder has a `new` message. The system bell rings once for each one that arrives while the monitor is running. The window never comes to the front by itself.

The dot in the top bar blinks on each check, and is red if the relay couldn't be read.

The **quiet** column shows, for example, `quiet 4h` when a builder seems to have gone silent: it picked up its latest message (status `read` or `done`), hasn't reported back since, and more than the set number of hours have passed.

## The Start button

When a builder has a new message, **Start** opens its session in a new terminal window, after asking you to confirm. It runs exactly this, in the session's work folder:

```
claude --resume <session_name> "check your relay inbox"
```

It adds no other flags, so Claude Code asks for permissions as usual. You watch the session and approve what it asks. The window stays open after Claude exits.

The session name and folder come from the header of `STATE.md` in the session's relay folder:

```
session_name: my-builder
work_folder: C:\path\to\project
```

The button is enabled only when all of these are true. If it's disabled, point at it to see why.

- The latest `to_builder` message is `new`.
- `session_name` is 1 to 64 letters, digits, `_` or `-`, and doesn't start with `-` (Claude would read that as a flag).
- `work_folder` is a full path to a folder that exists.
- No terminal the monitor started for that session is still open.

The monitor only knows about terminals it started itself since it was last opened. Before you confirm, make sure the session isn't open anywhere else: two windows on one session can lose messages.

Each start adds a line to `launch_log.txt` in this folder (git-ignored): time, session name, folder.

## Tests

In this folder, run:

```
python -m unittest discover -s tests -v
```

The tests use temporary folders, never a real relay, and never launch anything.

## History

`docs/history/` has the original build request, and `roadmap_md/` has later change requests.

## Licence

MIT. See [LICENSE](LICENSE).
