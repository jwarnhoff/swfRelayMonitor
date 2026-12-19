"""The Start button's logic: opens a builder session in a terminal window.

Reads two fields from a session's STATE.md and starts one fixed command.
Nothing here writes to the relay; the only file written is the launch log in
the tool folder.
"""

import itertools
import os
import re
import subprocess
import time

import relay_core as rc

STATE_FILE = "STATE.md"
STATE_FIELDS = ("session_name", "work_folder")
PROMPT = "check your relay inbox"
SESSION_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


class LogError(Exception):
    """The terminal was started, but launch_log.txt couldn't be written."""


# ---------------------------------------------------------------- STATE.md

def read_state(path):
    """The two launch fields from STATE.md's header, or None if it can't be read.

    Stops at the first blank line. A field that isn't there is ''.
    """
    state = dict.fromkeys(STATE_FIELDS, "")
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in itertools.islice(f, rc.MAX_HEADER_LINES):
                if not line.strip():
                    break
                key, _, value = line.partition(":")
                key = key.strip().lower()
                if key in state:
                    state[key] = value.strip()
    except OSError:
        return None
    return state


def valid_session_name(name):
    """Letters, digits, _ and -, at most 64.

    A leading '-' is refused too: claude would read the name as a flag.
    """
    return SESSION_NAME_RE.fullmatch(name) is not None and not name.startswith("-")


def start_problem(session, state, running):
    """Why the session can't be started now, or None if it can."""
    if state is None:
        return f"{STATE_FILE} is missing or can't be read"
    missing = [field for field in STATE_FIELDS if not state[field]]
    if missing:
        return f"{STATE_FILE} has no {' or '.join(missing)}"
    if not valid_session_name(state["session_name"]):
        return (f"session_name in {STATE_FILE} isn't valid: use 1 to 64 letters, "
                "digits, _ or -, not starting with -")
    work_folder = state["work_folder"]
    if not os.path.isabs(work_folder):
        return f"work_folder in {STATE_FILE} isn't a full path: {work_folder}"
    if not os.path.isdir(work_folder):
        return f"work_folder doesn't exist: {work_folder}"
    if running:
        return "The terminal started from here is still open"
    builder = session.folders.get("to_builder")
    if builder is None or builder.latest_status != "new":
        return "No new message in to_builder"
    return None


# ---------------------------------------------------------------- launching

def build_command(session_name):
    """The argument list. cmd /k keeps the window open after Claude exits."""
    if not valid_session_name(session_name):
        raise ValueError(f"invalid session name: {session_name!r}")
    return ["cmd", "/k", "claude", "--resume", session_name, PROMPT]


class Launcher:
    """Starts terminals and remembers which ones are still open."""

    def __init__(self, log_path, popen=subprocess.Popen):
        self.log_path = log_path
        self._popen = popen
        self._started = []  # (relay folder, session name, process)

    def is_running(self, folder, session_name):
        """True if a terminal started here for this session is still open.

        Matches on either name, so editing STATE.md can't allow a second one.
        """
        self._started = [s for s in self._started if s[2].poll() is None]
        return any(folder == f or session_name == n for f, n, _ in self._started)

    def start(self, folder, session_name, work_folder):
        """Open one terminal. Returns False if one is still open.

        Raises OSError if it can't be started, LogError if only the log failed.
        """
        command = build_command(session_name)
        if self.is_running(folder, session_name):
            return False
        process = self._popen(command, cwd=work_folder,
                              creationflags=subprocess.CREATE_NEW_CONSOLE)
        self._started.append((folder, session_name, process))
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(f"{stamp}\t{session_name}\t{work_folder}\n")
        except OSError as exc:
            raise LogError(str(exc)) from exc
        return True
