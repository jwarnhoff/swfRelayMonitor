# Change request: Relay Monitor, work-folder checks and two start-message rules

Please make these changes to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c folder-checks` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests. Pay attention to `session_problem` and `create_session` in `relay_create.py`, the Start enabling rules, the pre-flight panel, and `PROMPT` in `relay_launch.py`.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules: Python standard library only. Never run git commands except your own commits in this folder, on your branch. Reading files inside a `.git` folder or `.git` file is allowed. No new write powers. Don't open or change anything outside this folder.

## Why

1. A new session was created with the folder that *holds* the worktrees as its work folder, instead of the worktree itself. The folder existed, so nothing complained. A session started there would be on no branch, and its guards wouldn't load.
2. A folder can be a real worktree and still belong to another session. Two sessions in one folder would edit the same files on the same branch.
3. Sessions mark a `to_builder` message only when they finish, so a message being worked on still looks `new`. And a message that arrives during a run isn't seen until the next Start.

## The change

**1. A work folder must be a git checkout root.** One shared check, used everywhere below:
- The folder must exist and contain a `.git` folder (the main checkout) or a `.git` file (a worktree).
- Refuse anything else, with a clear message, for example: "`<folder>` isn't a git checkout: it has no .git. Pick the worktree folder itself, for example `…\antigravity_branches\<branch>`, not the folder that holds the worktrees."
- Also show the branch the folder has checked out (read from `HEAD`, as the pre-flight panel already does), so the person can see which branch they're picking.

**2. A work folder can belong to only one session.**
- Collect every session's `work_folder` from the `STATE.md` files of **every relay in `projects.json`**, not just the current project, plus the `.env` default project if there's no `projects.json`.
- Compare normalised paths: case-insensitive on Windows, resolved, no trailing separator.
- If another session already uses the folder, refuse and name it: "`<folder>` is already the work folder of `<session folder>` in project `<project>`."
- A relay that can't be read is skipped, with a note, rather than blocking.

**3. Where the checks apply:**
- **New session:** both checks before anything is created. Check 2 ignores the session being created.
- **The Browse button** in New session: run check 1 as soon as a folder is picked, and show the result (the branch, or the problem) under the field.
- **Start and the pre-flight panel:** before every Start, run check 1 and check 2 again (`STATE.md` can be edited after creation; check 2 ignores the session itself). If either fails, disable Start, and show the reason in the pre-flight panel in the warning color.

**4. Two rules added to the start message** (keep everything else as it is; no double quotes, because PowerShell would lose them):
> Mark a to_builder message read as soon as you start acting on it, and done when that work is finished. Before you end the run, check your to_builder folder again and handle any new message that arrived while you were working.

**5. README:** in "Adding a session", say that the work folder must be the worktree itself (a folder with `.git`), and that one folder belongs to one session.

## Tests

`unittest`, temporary folders:
- Check 1:
  - a folder with a `.git` folder: passes
  - a folder with a `.git` file: passes
  - the parent of worktrees: refused
  - a folder that doesn't exist: refused
  - the branch name read correctly
- Check 2:
  - the same folder in another session in the same project: refused
  - in another project: refused
  - a different case or a trailing slash: still caught
  - the session itself: ignored
  - an unreadable relay: skipped, with a note
- New session refuses before creating anything. Start is disabled, with the reason in the pre-flight panel, when `STATE.md` points to a bad or shared folder.
- The start message contains both new rules and no double quotes.

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders are fine.
- Commit on `folder-checks` in small, clear commits, including this request file. Don't merge into `main`.
- Show me: the test results, and what New session shows for a good folder, the parent folder and a folder another session already uses.
- Stop. No other changes.
