"""Claude Code runs this each time a session started by the monitor ends its turn.

It adds Claude's message to the run's log. If the message ends with the agreed
line, the work is finished, so it also leaves a file that tells the session's
window to close. After a question there's no such line, and the window stays open.

With auto-answer on, a message that ends with a question keeps the session working
instead: the hook tells Claude to choose for itself, at most twice per run.

If a finished session has a new message in its inbox, the hook keeps it working too, at
most three times per run and once for each message. It only reads the inbox: the session
itself marks its messages.

Arguments: the log file, the close file, "auto-answer" if that's on, and the session's
to_builder folder. Claude Code sends the details on stdin, and reads the decision to keep
working from stdout.
"""

import json
import re
import sys
import time
from pathlib import Path

import relay_core as rc
import relay_launch as rl

MAX_NUDGES = 2  # per run
NUDGE = ("Nobody is available to answer. Choose the option you would recommend, add it to "
         "Decided without you in your report, and continue. If this is one of the gates in "
         "your project rules, write your report to the architect instead and end with the "
         "finished line.")
MAX_INBOX_NUDGES = 3  # per run, counted separately
INBOX_NUDGE = ("A new message arrived in your inbox while you were working: {names}. Read it "
               "and act on it, marking it read and done as your project rules say, then finish "
               "as usual with the finished line.")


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


def new_messages(inbox):
    """The names of the new messages. Raises OSError if any message can't be read."""
    names = []
    for path in sorted(Path(inbox).iterdir()):
        if path.suffix.lower() == ".md" and path.is_file():
            with open(path, "rb"):  # read_status doesn't say if a file can't be opened
                pass
            if rc.read_status(path) == "new":
                names.append(path.name)
    return names


def count_inbox_nudge(inbox, nudged_file):
    """(number, names) of one more nudge, for messages without one, or None.

    nudged_file has a list of names for each nudge so far. Raises OSError or ValueError
    if the inbox or that file can't be read or saved: the file is what prevents a loop.
    """
    try:
        nudges = json.loads(nudged_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        nudges = []
    names = [name for name in new_messages(inbox) if not any(name in n for n in nudges)]
    if not names or len(nudges) >= MAX_INBOX_NUDGES:
        return None
    nudged_file.write_text(json.dumps(nudges + [names]), encoding="utf-8")
    return len(nudges) + 1, names


def run(stdin, log_file, close_file, auto_answer=False, inbox=None):
    def log(text):
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"{text}\n")

    def keep_working(reason):
        print(json.dumps({"decision": "block", "reason": reason}))

    data = json.load(stdin)
    message = data.get("last_assistant_message") or ""
    log(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{message}\n")
    # session_window.ps1 removes these two files together with the close file.
    nudges_file = Path(close_file).with_suffix(".nudges")
    nudged_file = Path(close_file).with_suffix(".inbox")
    if is_finished(message):
        nudge = None
        if inbox:
            try:
                nudge = count_inbox_nudge(inbox, nudged_file)
            except (OSError, ValueError) as exc:
                log(f"inbox not checked: {exc}")
        if nudge:
            number, names = nudge[0], ", ".join(nudge[1])
            log(f"inbox nudge {number} of {MAX_INBOX_NUDGES}: {names}")
            keep_working(INBOX_NUDGE.format(names=names))
        else:
            Path(close_file).write_text("finished", encoding="utf-8")
    elif auto_answer and asks_question(message):
        # After an inbox nudge it's this hook that keeps the session working.
        others = data.get("stop_hook_active") and not nudged_file.exists()
        nudge = count_nudge(nudges_file, others)
        if nudge:
            log(f"auto-answer nudge {nudge} of {MAX_NUDGES}")
            keep_working(NUDGE)


def parse_args(args):
    """(log file, close file, auto-answer, inbox). The last two are optional."""
    log_file, close_file, *options = args
    inbox = next((option for option in options if option != rl.AUTO_ANSWER_ARG), None)
    return log_file, close_file, rl.AUTO_ANSWER_ARG in options, inbox


if __name__ == "__main__":
    run(sys.stdin.buffer, *parse_args(sys.argv[1:]))
