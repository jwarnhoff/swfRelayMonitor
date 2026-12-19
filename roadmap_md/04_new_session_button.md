> Superseded by 06 Part 3

# Change request: Relay Monitor, a "New session" button

Please make this change to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c new-session` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules:
- Python standard library only.
- Until now, the tool never wrote to the relay folder. This change makes **one narrow exception**: the New session action may **create** a new session folder and its files. It never changes, renames, moves or deletes anything that already exists in the relay. Everything else stays read-only.
- The tool never runs git. The only git you run is your own commits in this folder, on your branch.
- Don't open or change anything outside this folder, except creating new session folders through the button below.

## Why

Sessions were set up by hand: a folder, two inboxes and a `STATE.md`. A new session should take one click and come out right every time.

## The change

**1. A "New session…" button in the top bar.** It opens a small dialog with three fields:
- **Folder name:** for example `_docs_session`. Must match `^_[a-z0-9_]{1,40}_session$`. Show the rule under the field.
- **Session name or ID:** the Claude Code session to resume. Must match `^[A-Za-z0-9_-]{1,64}$`. Under the field, show this hint: "Start the session first. Name it with /rename, or copy the ID that `claude` prints when you exit."
- **Work folder:** the folder the session runs in, with a "Browse…" button. Must exist.

**2. On Create:**
- If a folder with that name already exists in the relay, refuse with a clear message. Never overwrite or merge.
- Otherwise create:
  ```
  <relay>/<folder name>/to_architect/
  <relay>/<folder name>/to_builder/
  <relay>/<folder name>/STATE.md
  ```
- `STATE.md` contents:
  ```
  session_name: <session name or ID>
  work_folder: <work folder>

  Created by the Relay Monitor's New session button. The builder rewrites this file at each stop report; it keeps these two header lines.
  ```
- Create everything in a temporary folder inside the relay first, then rename it into place in one step, so a half-made session never appears. If anything fails, remove only the temporary folder the tool itself just made.
- Then show a confirmation with the line to add to the "Who's who" table in `ROUTING.md`, with a "Copy" button:
  ```
  | `<folder name>` (<describe the session>) | `<folder name>/to_builder/` | `<folder name>/to_architect/` |
  ```
  The monitor **doesn't** edit `ROUTING.md`. That file belongs to the architect.
- The new session appears in the table on the next check.

**3. README:** a short "Adding a session" section:
1. Start the Claude Code session in its work folder, and name it with `/rename` (or note its ID).
2. Click New session and fill in the three fields.
3. Give the architect the Who's who line to add to `ROUTING.md`.

## Tests

`unittest`, temporary folders:
- a successful creation: folders, `STATE.md` contents
- refusing an existing folder name, and leaving it untouched
- each validation rule: folder name, session name, a missing work folder
- a failure partway through leaves nothing behind except what already existed
- the Who's who line text

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders in the README and `.env.example` are fine.
- Commit on your branch in small, clear commits, including this request file. Don't merge into `main`.
- Show me: the test results, the search result, and a short description of the dialog.
- Stop. No other changes.
