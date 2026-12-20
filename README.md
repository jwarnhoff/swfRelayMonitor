# Relay Monitor

A small Windows desktop window over a file-based relay between AI coding sessions.

## How it works

Think of a small render farm:

| Render farm | Here | What it does |
|---|---|---|
| Supervisor | The architect session | Plans the work and puts jobs in the queue |
| Job queue | The relay, a shared folder of Markdown messages | Holds each job until you release it |
| Workers | Builder sessions | Each takes one job, does it, reports back and closes |
| Dailies | Logs and stop reports | What you review afterwards |

You're the one who releases the jobs. When the architect leaves a job for a builder, it waits as `Suspended`. You read it in the [pre-flight panel](#the-pre-flight-panel) and click **Start**. Nothing starts without your click.

A job is in one of these states, shown in the **run** column:

| State | Meaning |
|---|---|
| `Suspended` | A new message is waiting for the builder, and nothing is running |
| `Running 12m` | The builder's window is open. It may be waiting for your answer |
| `Complete 14:32` | It finished cleanly |
| `Failed 14:32`, in red | It ended with an error |
| `Stopped 14:32` | You clicked Stop, or closed the window yourself |

Watching is read-only, and the monitor never runs git. It writes to a project only when you create a relay or a session with it, and it asks first. Those actions only add: they never change, rename or delete what's there. The one exception is [Start fresh](#when-a-session-no-longer-exists), which changes one line in a session's `STATE.md`, also after asking.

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
- Each message starts with a header of `key: value` lines, ending at the first blank line. The monitor uses `status:`, which is `new`, `read` or `done`. The pre-flight panel also shows `from:`, `sent:`, `type:`, `re:` and `tools:`, if they're there:

```
from: architect
to: builder
sent: 2026-01-31 09:15
type: task
re: login page
status: new

The message itself. The pre-flight panel shows its first 20 lines.
```

## What you need

Python 3.12 or newer with tkinter (the python.org installer for Windows includes it). It needs no other packages. The tool is made for Windows, and the Start and Architect buttons work only there. They also need [Claude Code](https://claude.com/claude-code), with `claude` on your PATH.

## Setup

1. Download or clone this repository. In its folder, copy `.env.example` to `.env`.

   PowerShell:

   ```
   Copy-Item .env.example .env
   ```

   macOS/Linux:

   ```
   cp .env.example .env
   ```

2. Open `.env` and set `RELAY_DIR` to your relay folder. The path can be absolute:

   ```
   RELAY_DIR=C:\path\to\relay
   ```

   or relative to this repository's folder:

   ```
   RELAY_DIR=../relay
   ```

3. Start the tool: double-click `relay_monitor.bat`, or run `python relay_monitor.py`. For a `relay-monitor` command, see [Installing it as a command](#installing-it-as-a-command).

`.env` is never committed (it's git-ignored), so your paths stay on your machine. `settings.json` is created by the tool; you don't need to make it.

`.env` sets up one project, shown as "default". For more than one, or to skip this step, see [Projects](#projects). If you don't have a relay yet, leave `RELAY_DIR` out, start the tool and see [Starting a new relay](#starting-a-new-relay).

If `RELAY_DIR` is missing or the folder doesn't exist, the window says so. It reads `.env` again on every check, so you don't need to restart.

To start it at login, press `Win+R`, open `shell:startup`, and put a shortcut to `relay_monitor.bat` there.

## Installing it as a command

This is optional. In this repository's folder, run:

```
pip install -e .
```

Then `relay-monitor` opens the window from any folder. If the command isn't found, pip put it in a folder that isn't on your PATH. Pip names that folder in a warning, and `pip show -f swf-relay-monitor` lists where `relay-monitor.exe` is.

**Only this editable install (`-e`) is supported.** The tool uses files in its own folder: `templates/`, `session_window.ps1`, `architect_window.ps1`, `stop_hook.py`, `.env` and `settings.json`. A plain `pip install .` copies only the Python modules, so those files would be missing. Keep this folder where it is after installing. If you move it, run the command again.

## Projects

Each project has its own relay. Choose one in the **Project** box at the top. The monitor scans it right away and remembers it for next time. Start, Log and Stop work on the project you're looking at. A run in another project keeps going, and its row is there when you switch back.

**Add existing relay…** adds a relay that's already there. Choose the relay folder, or the project folder with `_relay` in it. It needs a `ROUTING.md` or at least one session folder.

The list is in `projects.json` in this folder (git-ignored). The buttons fill it in, or you can edit it yourself, starting from `projects.example.json`:

```
[
  {
    "name": "My project",
    "relay_dir": "C:\\path\\to\\project\\_relay",
    "repo_dir": "C:\\path\\to\\project"
  }
]
```

- Write each backslash twice. Relative paths start from this folder.
- `repo_dir` is optional. New session's **Browse…** button starts there, and the [Architect button](#the-architect-button) needs it.
- The `architect_...` fields in the example are optional too. The Architect button fills them in.
- While `projects.json` is missing or empty, the monitor uses `RELAY_DIR` from `.env` as a project named "default". When you add your first project with a button, "default" is copied into the list, so you keep it. After that, `RELAY_DIR` is no longer used.

## Starting a new relay

1. Click **New relay…** and choose your project's folder. The relay will be `_relay` inside it. If there already is one, the monitor leaves it alone and offers to add it to the list instead.
2. Give the project a name, and confirm.
3. If the project is a git repository, the monitor asks before adding this line to its `.gitignore`:

   ```
   _relay/*/
   ```

   Git then ignores the session folders, with their messages, but still tracks the three rule files. Those are the project's own rules, so they belong in its history.
4. Copy the line the monitor shows, and give it to the Claude chat that will be your architect:

   ```
   Read C:\path\to\project\_relay\ARCHITECT.md and follow its "First time" steps.
   ```

It creates three files, and no sessions yet:

- `ROUTING.md`: who's who, and the rules for messages, stop reports and branches
- `ARCHITECT.md`: the architect's standing instructions
- `ARCHITECT_STATE.md`: an empty one-page overview for the architect to fill in

They're made from the files in `templates/`. Edit those to change what new relays start with. `{{PROJECT_NAME}}` and `{{RELAY_PATH}}` are filled in for you.

## Adding a session

1. Click **New session…**, and fill in a folder name such as `_docs_session` and the work folder. Leave the session ID empty. The monitor creates the session's folder in the current relay, with its two inboxes and `STATE.md`, and makes the ID itself.

   The work folder must be the worktree itself: a folder with `.git` in it (a folder in the main checkout, a file in a worktree), not the folder that holds the worktrees. **Browse…** shows the branch of the folder you pick. One folder belongs to one session, across all your projects: two sessions in one folder would edit the same files on the same branch.
2. Give the architect the "Who's who" line the monitor shows, to add to `ROUTING.md`. The monitor doesn't edit that file.
3. When the architect sends work, press **Start**. The first Start creates the Claude session in its work folder. Later ones resume it.

To connect a Claude session that already exists, fill in its name or ID in step 1. Start then resumes it from the first time.

The monitor remembers which sessions it still has to create in `sessions_started.json` in this folder (git-ignored). If that file is missing or broken, it treats every session as existing.

If the relay is outside the session's work folder, also give the session access to it: see [Running a session](#running-a-session).

**Sessions that sit idle for long:** By default, Claude Code removes a session after 30 days without use. To keep them longer, raise `cleanupPeriodDays` in `~/.claude/settings.json`, for example to 90:

```
{
  "cleanupPeriodDays": 90
}
```

If one is removed anyway, see [When a session no longer exists](#when-a-session-no-longer-exists).

## Settings

You set these in `.env`. An environment variable with the same name takes priority. Your projects are in `projects.json`: see [Projects](#projects).

| Key | Meaning | Default |
|---|---|---|
| `RELAY_DIR` | The relay folder to watch, if you have no `projects.json` | none |
| `CLAUDE_PERMISSION_MODE` | How much a started session may do on its own: `default`, `acceptEdits`, `plan` or `auto` | `acceptEdits` |
| `AUTO_ANSWER` | Whether a started session answers its own questions, `on` or `off`: see [Auto-answer](#auto-answer) | `on` |

You change these in the window's top bar, and the tool saves them in `settings.json` (git-ignored):

| Key | Meaning | Default |
|---|---|---|
| `interval_seconds` | Seconds between checks, 5 to 600 | 30 |
| `quiet_hours` | Hours before a session counts as quiet, 1 to 24 | 3 |
| `project` | The project you looked at last | the first one |

## What the window shows

For each session's `to_architect` and `to_builder` folder:

- the latest message's number
- when it was received (the file's creation time)
- its status, or `?` if the header is missing or broken
- how many messages in the folder are `new`

A row is highlighted when its `to_architect` folder has a `new` message. The system bell rings once for each one that arrives while the monitor is running. The window never comes to the front by itself.

The dot in the top bar blinks on each check, and is red if the relay couldn't be read.

The **quiet** column shows, for example, `quiet 4h` when a builder seems to have gone silent: it picked up its latest message (status `read` or `done`), hasn't reported back since, and more than the set number of hours have passed.

## Running a session

When a builder has a new message, **Start** opens its session in a new PowerShell window straight away, so read the pre-flight panel first. You can watch it work, type to it and approve commands, as in any Claude Code window. When the work is finished, the window closes itself.

It runs this, in the session's work folder:

```
claude --resume <session_name> --permission-mode <mode> --disallowedTools AskUserQuestion --settings <hook file> "<instruction>"
```

The first Start of a session made with [New session](#adding-a-session) has `--session-id <session_name> -n <session folder>` instead of `--resume <session_name>`, which creates it.

`--disallowedTools AskUserQuestion` is there only while [auto-answer](#auto-answer) is on.

The instruction is:

> First read `<relay>\ROUTING.md` and your `<relay>\<session folder>\STATE.md`. check your relay inbox. Mark a to_builder message read as soon as you start acting on it, and done when that work is finished. Before you end the run, check your to_builder folder again and handle any new message that arrived while you were working. The owner is often away from this window, so do not ask about small choices: decide, go on, and mention it in your report. Stop only at the gates in your project rules, or before anything costly or hard to undo. If there is nothing new, you are finished. At such a gate, or if you cannot complete the work, write to the architect in your to_architect folder: say what stopped you, what is done so far and what you need. When you have finished, or have written to the architect because you cannot go on, end your last message with the line RELAY RUN COMPLETE, and this window closes by itself. Leave that line out while you are waiting for an answer or for work that is still running.

It has the full paths of those two files, so a project's `CLAUDE.md` doesn't need a line that points to the rules.

**How it closes:** the hook file adds one Claude Code hook, for this run only, next to the session's own settings. Each time Claude ends its turn, the hook saves Claude's message to the run's log. If the message ends with `RELAY RUN COMPLETE`, the window closes about five seconds later, unless [a new message arrived](#messages-that-arrive-during-a-run). After a question, it stays open and waits for you, unless [auto-answer](#auto-answer) is on. If Claude forgets the line, the window also stays open: click **Stop**, or type `/exit`.

**Choosing a mode:** `CLAUDE_PERMISSION_MODE` in `.env` decides what the session may do without asking you.

- `auto` is the recommended mode for builder sessions. It doesn't prompt for routine commands, such as tests and git commits: a classifier approves those and blocks risky ones. It still asks for anything on the session's ask list, and still blocks anything on its deny list. If it blocks several actions in a row, it can pause and go back to prompting you.
- `acceptEdits` lets the session edit files in its work folder, but asks about most commands.
- `default` asks about edits too.
- `plan` only lets it read and plan.

Any other value, including `bypassPermissions`, disables Start.

Auto mode doesn't check what a command costs. If a command can spend money, put it on the session's ask list (`permissions.ask` in its Claude Code settings).

If the relay is outside the session's work folder, add it to `permissions.additionalDirectories` in that folder's `.claude/settings.local.json`, so the session can write its reports without asking.

### Auto-answer

Sessions stop to ask questions, and most of the time you'd pick the option they recommend. With auto-answer on, a session picks that option itself, keeps working, and lists each choice in its next report under **Decided without you**: what it chose, the main alternative, and why. That list is where you review the choices, in one go. If you disagree with one, have the architect reverse it in the next message.

It's on by default. To turn it off, set this in `.env`; it applies from the next Start:

```
AUTO_ANSWER=off
```

It works in two ways, besides an extra instruction in the start message:

- **No question tool:** the session starts without `AskUserQuestion`, the tool behind the multiple-choice pop-up.
- **A nudge:** if Claude ends its turn without the finished line, and the last paragraph has a question mark in it, the hook tells it to choose for itself and carry on. This happens at most 2 times per run. After that, the window stays open and waits for you. Each nudge is a line in the run's log.

The gates still stop. For money, merges, anything only the owner may decide, or a design choice no plan covers, the session is told to write to the architect and finish instead of choosing. Auto-answer doesn't approve commands either: a permission prompt still waits for you.

New relays explain the list in `ROUTING.md`. For a relay you already have, copy the "Decided without you" part from `templates/ROUTING.md` into its `ROUTING.md`.

### Messages that arrive during a run

The architect can write to a session while it's working. When the session says it's finished, the hook checks its `to_builder` folder before the window closes. If there are messages with status `new`, it names them and tells the session to handle them and then finish as usual.

- **Only at the end:** without the finished line, the hook doesn't look at the inbox, so a session is never interrupted halfway.
- **One nudge per message:** if a message is still `new` after that, the window closes anyway. The row then shows the message as waiting, as usual.
- **At most 3 nudges per run**, counted separately from the [auto-answer](#auto-answer) ones. Each is a line in the run's log.
- **Read-only:** the hook never changes a message. The session marks it `read` and `done` itself.

If the inbox can't be read, the window closes as usual, and the log says why.

### The pre-flight panel

The panel below the table shows the selected row. Click a row to select it. Until you do, it's the first row with a waiting job.

- **The job:** the latest `new` message in `to_builder`, with its number, its `from`, `sent`, `type` and `re` lines (`?` if one is missing) and the first 20 lines of its text. Without a `new` message, it says "Nothing waiting".
- **Where:** the session's work folder, and the git branch checked out there. The monitor reads the branch from the `.git` folder; it doesn't run git.
- **Tools:** the message's `tools:` line, if it has one.
- **Mode:** the permission mode Start will use.
- **Auto-answer:** on or off. See [Auto-answer](#auto-answer).

Start doesn't ask for confirmation, so also check that the session isn't open anywhere else: two copies of one session can lose messages. The monitor only knows about windows it opened since it was last started.

### The row

The **run** column shows the [job's state](#how-it-works). After a run, it stays until a new job arrives or you click Start again. If a job failed or was stopped while its message is still `new`, the row shows that, not `Suspended`, and you can start it again. After an error, the window stays open until you press a key, so you can read it.

**Log** opens the session's latest log, with each of Claude's messages. **Stop** closes the window, after asking you to confirm. A command that Claude had already started, such as a test run, may still finish by itself.

Logs are in `logs/` in this folder, one file per run: `<session_name>_<YYYY-MM-DD_HHMMSS>.txt`. Each start also adds a line to `launch_log.txt`: time, session name, folder, log file. Both are git-ignored.

### When a session no longer exists

If Claude Code has removed the session, its window says "This session no longer exists" and waits for a key. Press one: the row then shows `Failed`, and the pre-flight panel offers **Start fresh**. After asking you to confirm, it puts a new ID in the `session_name:` line of the session's `STATE.md`, and changes nothing else. The next Start creates the new session. It doesn't know the old conversation, only what's in its files.

If you close the window in another way, the row shows `Stopped` and there's no Start fresh. Click Start again, and press a key this time.

### When Start is enabled

The session name and folder come from the header of `STATE.md` in the session's relay folder:

```
session_name: my-builder
work_folder: C:\path\to\project
```

Start is enabled only when all of these are true. If it's disabled, point at it to see why.

- The latest `to_builder` message is `new`.
- `session_name` is the session's name or ID: 1 to 64 letters, digits, `_` or `-`, and doesn't start with `-` (Claude would read that as a flag).
- `work_folder` is a full path to a git checkout (a folder with `.git` in it), and no other session in any of your projects has the same one. If not, the pre-flight panel also shows the reason, in red. A relay that can't be read is skipped, and the panel says so.
- `CLAUDE_PERMISSION_MODE` is one of the allowed values, and `AUTO_ANSWER` is `on` or `off`.
- No window the monitor opened for that session is still open.

If you close the monitor during a run, the session's window stays open and still closes itself when it's finished.

## The Architect button

Use this if a project's architect is a Claude Code session. If it's a chat in a desktop app, you don't need it.

**Architect**, in the top bar, works when the project has a `repo_dir` that exists in `projects.json`.

1. The first click opens a small dialog. Choose a name, a permission mode and, if you like, a text file with standing instructions. The monitor makes a new session ID and saves it all in `projects.json`. Nothing starts yet.
2. The next click opens the architect in its own window, in `repo_dir`:

   ```
   claude --session-id <id> -n <name> --permission-mode <mode> [--append-system-prompt-file <file>]
   ```

3. After that, each click resumes the same session:

   ```
   claude --resume <id> --permission-mode <mode> [--append-system-prompt-file <file>]
   ```

The architect is long-running, so its window stays open until you leave Claude. Until then, the button says "Architect running" and is disabled. The monitor only knows about windows it opened since it was last started.

| Field in `projects.json` | Meaning | Default |
|---|---|---|
| `architect_session_id` | The session's ID, a UUID. Leave it out, and the button makes one | none |
| `architect_name` | The session's name in Claude Code | `<project name>-architect` |
| `architect_prompt_file` | A text file with standing instructions | none |
| `architect_mode` | `default`, `acceptEdits`, `plan` or `auto` | `default` |
| `architect_started` | `true` once the session has been opened | `false` |

Claude only saves a session once you've sent it a message. If you close the first window before that, the next click says "No conversation found". Set `architect_started` to `false` and click again.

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
