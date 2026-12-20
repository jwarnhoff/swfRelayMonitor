# Change request: Relay Monitor, auto-answer (sessions choose the recommended option)

Please make this change to the existing Relay Monitor, and nothing else.

## First, get oriented (read only)

You're in the Relay Monitor's own folder: the root of this repository, the folder you were started in.

1. Run `git branch --show-current`. If you're on `main`, create a branch with `git switch -c auto-answer` and work there. If you're on any other branch, stop and tell me.
2. Read `README.md`, every file in `roadmap_md/`, the code and the tests. Pay attention to `PROMPT` and `DONE_LINE` in `relay_launch.py` and to `stop_hook.py`.
3. Run the existing tests and confirm they pass before you change anything.
4. Check Claude Code's hooks documentation (https://code.claude.com/docs/en/hooks) for the exact Stop-hook output that keeps a session working (`decision: "block"` with a `reason`), and whether the Stop hook's input includes a field such as `stop_hook_active`. Use what the documentation says, not a guess, and note it in your report.

Standing rules: Python standard library only. Never run git except your own commits in this folder, on your branch. No new write powers. Don't open or change anything outside this folder.

## Why

Builder sessions started with Start still stop to ask questions: the multiple-choice question pop-up, or a question in plain text that leaves the window waiting. I nearly always pick the recommended option. With auto-answer on, a session picks its own recommended option, keeps working, and lists every such choice in its report, so I review them afterwards in one batch. The real gates (the stop conditions in the project's rules) still stop.

## The change

**1. A setting.** A new `.env` key, `AUTO_ANSWER`, with the values `on` or `off`, default **`on`**. Add it, with a comment, to `.env.example`. The pre-flight panel shows "Auto-answer: on" or "off".

**2. When it's on, Start launches with the question tool removed.** Add `--disallowedTools AskUserQuestion` to the session's command (an argument list, as now). With it off, the command is exactly as today.

**3. When it's on, the start message gains this instruction** (keep the existing `PROMPT` text, `DONE_LINE` behaviour and gates as they are, and add these sentences; no double quotes, because PowerShell would lose them):

> Nobody can answer questions during this run. Wherever you would ask a question or choose between options, choose the option you would recommend and carry on. In your next report to the architect, list every such choice under a heading Decided without you: one line each with what you chose, the main alternative, and why. This does not apply to the gates in your project rules (money, merges, anything only the owner may decide, a design choice no plan covers): those still stop, with a report to the architect.

**4. When it's on, the Stop hook catches questions asked in plain text.**
- When a turn ends **without** `DONE_LINE`, and the last paragraph of the message contains a `?`, the hook tells Claude Code to keep the session working, with this reason:
  > Nobody is available to answer. Choose the option you would recommend, add it to Decided without you in your report, and continue. If this is one of the gates in your project rules, write your report to the architect instead and end with the finished line.
- **Loop guard:** at most **2** such nudges per run. Count them in a small file next to the run's close file, and remove it with the close file. Also honour the documentation's own loop-guard field, if it has one. After the limit, let the turn end normally: the window stays open for me, as today.
- With `DONE_LINE` present, or with auto-answer off, the hook behaves exactly as today.
- Every nudge is written to the run's log as one line: "auto-answer nudge 1 of 2".

**5. Templates.** In `templates/ROUTING.md`, add the Decided without you section to the stop-report format: what it is, and that the architect reviews it with the owner and can reverse any choice in the next message.

**6. README.** Add an "Auto-answer" section: what it does, the `.env` setting, the two mechanisms (no question tool, and the hook's nudge with its limit of 2), that the gates still stop, and that the Decided without you list is where the owner reviews the choices.

## Not in this request (parked)

Branching out to try several options in parallel worktrees, evaluating them, and keeping the best. That's a later request.

## Tests

`unittest`, temporary folders, nothing really launched:
- With `AUTO_ANSWER` on, off and missing (default on): the exact argument list, with and without `--disallowedTools AskUserQuestion`, and the start message with and without the added instruction.
- The Stop hook:
  - a question without the finished line gets a nudge, with the exact output format from the documentation
  - the second nudge works; the third doesn't happen
  - the finished line present means no nudge, and the window closes as now
  - no `?` means no nudge
  - auto-answer off means no nudge
  - the counter file is removed with the close file
  - each nudge appears in the log
- The template contains the Decided without you section.

Run all the tests, old and new, and show me the results.

## When done

- Search every tracked file for absolute paths and personal names. Placeholders are fine.
- Commit on `auto-answer` in small, clear commits, including this request file. Don't merge into `main`.
- Show me: the test results, what the hook documentation said, and the final start message text.
- Stop. No other changes.
