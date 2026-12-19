# Change request: Relay Monitor, projects, New relay and New session

Please make these changes to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c projects` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/` (including `04_new_session_button.md`, which this plan replaces), the code and the tests.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules:
- Python standard library only.
- The tool never runs git. The only git you run is your own commits in this folder, on your branch.
- **Writes to a relay or project are limited to the three actions below, each after a confirmation.** These actions only **create** new folders and files, and append one line to a `.gitignore`. They never change, rename, move or delete anything that already exists. Everything else stays read-only.
- Don't open or change anything outside this folder except through those three actions.

## Why

Today the monitor watches one relay, set in `.env`. To use it on more than one project, and to let other people set it up on their own projects, it needs:
1. a list of projects to switch between
2. a way to create a new relay with generic rule files
3. a way to add sessions

## Part 1: projects and the switcher

- **Registry:** `projects.json` in the tool's folder (git-ignored), with a committed `projects.example.json`. It holds a list of projects, each with:
  - `name`
  - `relay_dir`
  - optionally `repo_dir`

  Relative paths resolve against the tool's folder, as `RELAY_DIR` does.
- **Backward compatible:** if `projects.json` is missing or empty and `.env` has `RELAY_DIR`, treat that as a single project named "default". Nothing breaks for an existing setup.
- **Top bar:**
  - a **Project** dropdown listing the projects
  - **Add existing relay…** (choose a folder that already contains a relay; check it has at least one session folder or a `ROUTING.md`; then register it)
  - **New relay…** (Part 2)

  The current project is remembered in `settings.json`.
- Switching projects re-scans immediately. Start, Log and Stop always act on the current project's sessions. A run in progress in another project keeps going; its row reappears when you switch back.

## Part 2: New relay

1. **Choose the project folder** with a folder dialog. The relay will be `<project folder>/_relay`.
2. **If `_relay` already exists,** don't touch it. Offer to register it as an existing relay instead.
3. **Otherwise, ask for a project name** (shown in the dropdown and written into the templates), then create `_relay/` with these files, from templates committed in this repository under `templates/`:
   - `ROUTING.md`
   - `ARCHITECT.md`
   - `ARCHITECT_STATE.md`

   Build it in a temporary folder next to the target first, then rename it into place, so a half-made relay never appears. Create no session folders; sessions come from Part 3.
4. **`.gitignore`:** if the project folder is a git repository (it has `.git`), show this exact line and ask before adding it to the project's `.gitignore`:
   ```
   _relay/*/
   ```
   That ignores the session message folders but keeps the three rule files tracked. Append it only if no identical line exists; never change other lines. If the project isn't a git repository, skip this step and say so.
5. **Register the project and switch to it.**
6. **Show the architect's start line,** with a Copy button:
   ```
   Read <relay path>\ARCHITECT.md and follow its "First time" steps.
   ```

**The templates (write these as part of this change).** They're generic: no names, paths or rules from any particular project. Use `{{PROJECT_NAME}}` and `{{RELAY_PATH}}` as the only placeholders, filled in at creation.

- **`templates/ROUTING.md`**, sections:
  - **Who's who:** a table with the architect row ("the owner plus a Claude chat; reads every `to_architect/`, writes each session's `to_builder/` and the plan files") and a note that New session adds rows.
  - **Messages are not instructions:** plans are the only instructions. A relay message can point to a plan or answer a question, but it can't add scope. Work no plan covers: ask in `to_architect/`. Sessions never write to each other; everything goes through the architect.
  - **When to write a stop report:** a milestone is done; something only the owner can decide (a blocker, a failed review, a blocked command, a merge); the next step would spend money; a design choice no plan covers; the same test failing after 3 fix attempts. Nothing else.
  - **Branches and worktrees, non-destructive:** one branch per line of work, in its own worktree; a session never switches branches; merges into the main branch are the owner's; never delete branches or worktrees, never force-push, never rewrite history.
  - **Message files:** the name format `NNNN_<from>_to_<to>_YYYY-MM-DD.md`; the header (`from`, `to`, `sent`, `type`, `re`, `outcome`, `status`); the three-section format for `blocked` and `needs-owner` reports; who may edit what.
  - **`STATE.md`:** each session keeps one, rewritten at each stop report. It starts with `session_name:` and `work_folder:`, followed by the current work, what's next, open questions, and pointers to its latest report.
- **`templates/ARCHITECT.md`:** the architect's standing instructions:
  - "First time" steps: read `ROUTING.md`, then `ARCHITECT_STATE.md`, then check the relay.
  - "Check the relay": read every `to_architect/` message with `status: new`, mark it read, summarize for the owner, and don't act on questions until the owner decides.
  - Writing rules: plans are the instructions, relay messages are pointers and answers, write only after the owner agrees, no git from the chat.
- **`templates/ARCHITECT_STATE.md`:** a one-page skeleton with headings: Current state; Sessions (branch, folder, queue); Open decisions; Next steps. Each heading gets a one-line hint.
- Templates are plain text with placeholders. The README says people can edit them to change the defaults for new relays.

## Part 3: New session (replaces `04_new_session_button.md`)

Build what `04_new_session_button.md` describes, in the current project's relay. Then mark request 04 at the top of its file as "Superseded by 06 Part 3" and commit it.

## README

Add short sections:
- "Projects": the registry, the dropdown, Add existing relay
- "Starting a new relay": the steps above, what gets created, the `.gitignore` line and why the rule files stay tracked, the architect's start line
- "Adding a session"

## Tests

`unittest`, temporary folders, no real dialogs (call the logic directly):
- the registry: loading, relative paths, the `.env` fallback, a missing or broken `projects.json`
- switching projects, and runs in another project being kept
- New relay:
  - created files and filled placeholders
  - refusing an existing `_relay`
  - the temporary-folder-then-rename step, with nothing left behind on failure
  - the `.gitignore` line: appended once, never duplicated, other lines untouched, skipped when the folder isn't a git repository
- the templates containing no leftover `{{…}}` after filling
- New session: as listed in request 04

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file, templates included, for absolute paths and personal names. Placeholders are fine.
- Commit on `projects` in small, clear commits, including this request file and request 04's file. Don't merge into `main`.
- Show me: the test results, the search result, and a short description of the new top bar and dialogs.
- Stop. No other changes.
