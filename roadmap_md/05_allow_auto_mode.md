# Change request: Relay Monitor, allow auto mode

Please make this one change to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c auto-mode` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests.
3. Run the existing tests and confirm they pass before you change anything.

Standing rules: Python standard library only. Never run git except your own commits in this folder, on your branch. Don't open or change anything outside this folder.

## Why

In `acceptEdits` mode, a builder session asks for approval on almost every terminal command (tests, git), which defeats the Start button. Claude Code's auto mode uses a classifier to approve routine actions and block risky ones. Deny rules still block, and explicit ask rules still ask.

## The change

- Add `auto` to the allowed values of `CLAUDE_PERMISSION_MODE`. The allowed set becomes `default`, `acceptEdits`, `plan`, `auto`.
- `bypassPermissions`, and anything else, stays refused (the Start button is disabled, with a tooltip explaining why).
- Don't change the default. It stays `acceptEdits`; I'll set `auto` myself in my `.env`.
- `.env.example`: update the comment for `CLAUDE_PERMISSION_MODE` to list the four allowed values, with one line each, and note that `auto` keeps deny rules and ask rules in force.
- README: add a few lines on choosing a mode. `auto` is the recommended mode for builder sessions, because it doesn't prompt for routine commands, still asks for anything on the session's ask list, and still blocks anything on its deny list. Note that auto mode can pause and fall back to prompting if it blocks several actions in a row.
- Update the Start confirmation text if it names the mode's behaviour, so it stays accurate for `auto`.

## Tests

Update the permission-mode tests: `auto` allowed, `bypassPermissions` still refused, the default unchanged. Run all the tests and show me the results.

## When done

- Search every tracked file for absolute paths and personal names.
- Commit on your branch, including this request file. Don't merge into `main`.
- Show me the test results.
- Stop. No other changes.
