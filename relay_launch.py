"""The Start button's logic: runs a builder session for one round of work.

Reads two fields from a session's STATE.md and starts one fixed command,
hidden, with its output in a log file. Nothing here writes to the relay; the
only files written are the launch log and the run logs in the tool folder.
"""

import itertools
import os
import re
import subprocess
import time
from pathlib import Path

import relay_core as rc

STATE_FILE = "STATE.md"
STATE_FIELDS = ("session_name", "work_folder")
# The monitor never writes to the relay, so the session itself has to report a problem.
PROMPT = ("check your relay inbox. Nobody can answer questions during this run. "
          "If you cannot complete the work, or something you need is refused, write to "
          "the architect in your to_architect folder before you finish: say what stopped "
          "you, what is done so far and what you need.")
PERMISSION_MODES = ("default", "acceptEdits", "plan")
STOP_WAIT_SECONDS = 5
SESSION_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


class LogError(Exception):
    """The run was started, but launch_log.txt couldn't be written."""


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


def start_problem(session, state, running, mode):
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
    if mode not in PERMISSION_MODES:
        return (f"CLAUDE_PERMISSION_MODE is {mode}, which isn't allowed: "
                f"use {', '.join(PERMISSION_MODES[:-1])} or {PERMISSION_MODES[-1]}")
    if running:
        return "A run started from here is still going"
    builder = session.folders.get("to_builder")
    if builder is None or builder.latest_status != "new":
        return "No new message in to_builder"
    return None


# ---------------------------------------------------------------- launching

def build_command(session_name, mode):
    """The argument list. Print mode (-p) ends by itself when the work is done."""
    if not valid_session_name(session_name):
        raise ValueError(f"invalid session name: {session_name!r}")
    if mode not in PERMISSION_MODES:
        raise ValueError(f"permission mode not allowed: {mode!r}")
    return ["claude", "-p", "--resume", session_name, "--permission-mode", mode, PROMPT]


def newest_log(logs_dir, session_name):
    """The path of the session's latest log file, or None."""
    pattern = re.compile(re.escape(session_name) + r"_\d{4}-\d\d-\d\d_\d{6}\.txt")
    try:
        names = [name for name in os.listdir(logs_dir) if pattern.fullmatch(name)]
    except OSError:
        return None
    return Path(logs_dir) / max(names) if names else None


class Run:
    """One started process and how it ended."""

    def __init__(self, session_name, process, started):
        self.session_name = session_name
        self._process = process
        self._started = started
        self._finished = None  # when its end was first seen
        self._stopped = False

    @property
    def state(self):
        """'running', 'done', 'failed' or 'stopped'."""
        code = self._process.poll()
        if code is None:
            return "running"
        if self._finished is None:
            self._finished = time.time()
        if self._stopped:
            return "stopped"
        return "done" if code == 0 else "failed"

    def text(self):
        state = self.state
        if state == "running":
            return f"running {int((time.time() - self._started) // 60)}m"
        text = f"{state} {time.strftime('%H:%M', time.localtime(self._finished))}"
        return f"{text} (exit {self._process.poll()})" if state == "failed" else text

    def stop(self):
        """End this run's process. Returns False if it had already ended."""
        if self.state != "running":
            return False
        self._process.terminate()
        self._stopped = True
        try:
            self._process.wait(timeout=STOP_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            pass  # still shown as running until it's gone
        return True


class Launcher:
    """Starts runs and remembers the latest one for each relay folder."""

    def __init__(self, log_path, logs_dir, popen=subprocess.Popen):
        self.log_path = log_path
        self.logs_dir = Path(logs_dir)
        self._popen = popen
        self._runs = {}  # relay folder -> its latest Run

    def run_for(self, folder):
        """The latest run started for this relay folder, or None."""
        return self._runs.get(folder)

    def is_running(self, folder, session_name):
        """True if a run started here for this session is still going.

        Matches on either name, so editing STATE.md can't allow a second one.
        """
        return any(run.state == "running"
                   and (folder == run_folder or session_name == run.session_name)
                   for run_folder, run in self._runs.items())

    def start(self, folder, session_name, work_folder, mode):
        """Start one hidden run. Returns False if one is still going.

        Raises OSError if it can't be started, LogError if only launch_log.txt failed.
        """
        command = build_command(session_name, mode)
        if self.is_running(folder, session_name):
            return False
        started = time.time()
        local = time.localtime(started)
        log_file = self.logs_dir / f"{session_name}_{time.strftime('%Y-%m-%d_%H%M%S', local)}.txt"
        self.logs_dir.mkdir(exist_ok=True)
        try:
            with open(log_file, "ab") as output:
                # No stdin: in print mode claude would otherwise wait for piped input.
                process = self._popen(command, cwd=work_folder, stdin=subprocess.DEVNULL,
                                      stdout=output, stderr=subprocess.STDOUT,
                                      creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            log_file.unlink(missing_ok=True)  # nothing ran, so there's no log
            raise
        self._runs[folder] = Run(session_name, process, started)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", local)
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(f"{stamp}\t{session_name}\t{work_folder}\t{log_file.name}\n")
        except OSError as exc:
            raise LogError(str(exc)) from exc
        return True
