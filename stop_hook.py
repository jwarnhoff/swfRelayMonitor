"""Claude Code runs this each time a session started by the monitor ends its turn.

It adds Claude's message to the run's log. If the message ends with the agreed
line, the work is finished, so it also leaves a file that tells the session's
window to close. After a question there's no such line, and the window stays open.

With auto-answer on, a message that ends with a question keeps the session working
instead: the hook tells Claude to choose for itself, at most twice per run.

Arguments: the log file, the close file, and "auto-answer" if that's on. Claude Code
sends the details on stdin, and reads the decision to keep working from stdout.
"""

import json
import re
import sys
import time
from pathlib import Path

import relay_launch as rl

MAX_NUDGES = 2  # per run
NUDGE = ("Nobody is available to answer. Choose the option you would recommend, add it to "
         "Decided without you in your report, and continue. If this is one of the gates in "
         "your project rules, write your report to the architect instead and end with the "
         "finished line.")


def is_finished(message):
    lines = message.split("\n")
    last = next((line for line in reversed(lines) if line.strip()), "")
    return last.strip(" \t\r*_`.") == rl.DONE_LINE


def asks_question(message):
    """True if there's a question mark in the last paragraph."""
    return "?" in re.split(r"\n\s*\n", message.strip())[-1]


def count_nudge(nudges_file, already_continuing):
    """Count one more nudge and return its number, or None if there shouldn't be one.

    If the count can't be read or saved there's no nudge: the count is what prevents a
    loop. The same goes if a stop hook already keeps the session working, but not ours.
    """
    try:
        count = int(nudges_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        count = 0
    except (OSError, ValueError):
        return None
    if count >= MAX_NUDGES or (already_continuing and count == 0):
        return None
    try:
        nudges_file.write_text(str(count + 1), encoding="utf-8")
    except OSError:
        return None
    return count + 1


def run(stdin, log_file, close_file, auto_answer=False):
    data = json.load(stdin)
    message = data.get("last_assistant_message") or ""
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{message}\n\n")
    if is_finished(message):
        Path(close_file).write_text("finished", encoding="utf-8")
    elif auto_answer and asks_question(message):
        # session_window.ps1 removes this file together with the close file.
        nudge = count_nudge(Path(close_file).with_suffix(".nudges"),
                            data.get("stop_hook_active"))
        if nudge:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"auto-answer nudge {nudge} of {MAX_NUDGES}\n")
            print(json.dumps({"decision": "block", "reason": NUDGE}))


if __name__ == "__main__":
    run(sys.stdin.buffer, sys.argv[1], sys.argv[2],
        auto_answer=sys.argv[3:] == [rl.AUTO_ANSWER_ARG])
