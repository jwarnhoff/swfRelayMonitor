"""Claude Code runs this each time a session started by the monitor ends its turn.

It adds Claude's message to the run's log. If the message ends with the agreed
line, the work is finished, so it also leaves a file that tells the session's
window to close. After a question there's no such line, and the window stays open.

Arguments: the log file, the close file. Claude Code sends the details on stdin.
"""

import json
import sys
import time
from pathlib import Path

import relay_launch as rl


def is_finished(message):
    lines = message.split("\n")
    last = next((line for line in reversed(lines) if line.strip()), "")
    return last.strip(" \t\r*_`.") == rl.DONE_LINE


def run(stdin, log_file, close_file):
    message = json.load(stdin).get("last_assistant_message") or ""
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{message}\n\n")
    if is_finished(message):
        Path(close_file).write_text("finished", encoding="utf-8")


if __name__ == "__main__":
    run(sys.stdin.buffer, sys.argv[1], sys.argv[2])
