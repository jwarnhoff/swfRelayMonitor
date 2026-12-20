"""The Start and Architect buttons' logic: opens Claude sessions in their own windows.

Reads two fields from a session's STATE.md and starts one fixed command in a
PowerShell window (session_window.ps1), which closes when the session says it's
finished (stop_hook.py). Nothing here writes to the relay; the only files
written are the launch log, the run files and sessions_started.json in the tool folder.

The architect is different: it's long-running, so its window (architect_window.ps1)
never closes by itself.
"""

import itertools
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import relay_core as rc

STATE_FILE = "STATE.md"
STATE_FIELDS = ("session_name", "work_folder")
TOOL_DIR = Path(__file__).resolve().parent
DONE_LINE = "RELAY RUN COMPLETE"  # the session ends its last message with this
# The monitor never writes to the relay, so the session itself has to report a problem.
# No double quotes in here: PowerShell would lose them.
PROMPT = ("check your relay inbox. Mark a to_builder message read as soon as you start "
          "acting on it, and done when that work is finished. Before you end the run, check "
          "your to_builder folder again and handle any new message that arrived while you "
          "were working. The owner is often away from this window, so do not ask "
          "about small choices: decide, go on, and mention it in your report. Stop only at "
          "the gates in your project rules, or before anything costly or hard to undo. If "
          "there is nothing new, you are finished. At such a gate, or if you cannot complete "
          "the work, write to the architect in your to_architect folder: say what stopped "
          "you, what is done so far and what you need. When you have finished, or have "
          "written to the architect because you cannot go on, end your last message with the "
          f"line {DONE_LINE}, and this window closes by itself. Leave that line out while "
          "you are waiting for an answer or for work that is still running.")
# Added to PROMPT when auto-answer is on.
AUTO_ANSWER_PROMPT = (
    "Nobody can answer questions during this run. Wherever you would ask a question or "
    "choose between options, choose the option you would recommend and carry on. In your "
    "next report to the architect, list every such choice under a heading Decided without "
    "you: one line each with what you chose, the main alternative, and why. This does not "
    "apply to the gates in your project rules (money, merges, anything only the owner may "
    "decide, a design choice no plan covers): those still stop, with a report to the "
    "architect.")
AUTO_ANSWER_VALUES = ("on", "off")
AUTO_ANSWER_ARG = "auto-answer"  # tells stop_hook.py that it's on
PERMISSION_MODES = ("default", "acceptEdits", "plan", "auto")
WINDOW_CLOSED = 0xC000013A  # exit code when a console window is closed by hand
SESSION_GONE = 44  # exit code of session_window.ps1 when the conversation no longer exists
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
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


def start_problem(session, state, folder_problem, running, mode, auto_answer):
    """Why the session can't be started now, or None if it can.

    folder_problem is what relay_folders.py found wrong with the work folder, or None.
    """
    if state is None:
        return f"{STATE_FILE} is missing or can't be read"
    missing = [field for field in STATE_FIELDS if not state[field]]
    if missing:
        return f"{STATE_FILE} has no {' or '.join(missing)}"
    if not valid_session_name(state["session_name"]):
        return (f"session_name in {STATE_FILE} isn't valid: use 1 to 64 letters, "
                "digits, _ or -, not starting with -")
    if folder_problem:
        return f"work_folder in {STATE_FILE}: {folder_problem}"
    if mode not in PERMISSION_MODES:
        return (f"CLAUDE_PERMISSION_MODE is {mode}, which isn't allowed: "
                f"use {', '.join(PERMISSION_MODES[:-1])} or {PERMISSION_MODES[-1]}")
    if auto_answer not in AUTO_ANSWER_VALUES:
        return f"AUTO_ANSWER is {auto_answer}, which isn't allowed: use on or off"
    if running:
        return "A run started from here is still going"
    builder = session.folders.get("to_builder")
    if builder is None or builder.latest_status != "new":
        return "No new message in to_builder"
    return None


# ---------------------------------------------------------------- started sessions

class StartedSessions:
    """Which sessions the monitor still has to create, in sessions_started.json.

    The file maps the ID of each session made with New session to false, and to true
    after its first Start. Any other session counts as started, and so does every
    session if the file is missing or broken: resuming is safe for existing sessions.
    """

    def __init__(self, path):
        self.path = Path(path)

    def _read(self):
        """The valid entries. Raises OSError if the file is there but can't be read."""
        try:
            entries = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}
        if not isinstance(entries, dict):
            return {}
        return {session_id: started for session_id, started in entries.items()
                if UUID_RE.fullmatch(session_id) and isinstance(started, bool)}

    def _set(self, session_id, started):
        entries = {**self._read(), session_id: started}
        temp = self.path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, self.path)

    def is_started(self, session_id):
        try:
            return self._read().get(session_id, True)
        except OSError:
            return True

    def add(self, session_id):
        """Remember a new ID as not started yet. Raises OSError if it can't be saved."""
        self._set(session_id, False)

    def mark_started(self, session_id):
        """Raises OSError if it can't be saved."""
        if not self.is_started(session_id):
            self._set(session_id, True)


# ---------------------------------------------------------------- launching

def python_exe():
    """python.exe, also when the monitor itself runs in pythonw.exe."""
    python = Path(sys.executable).with_name("python.exe")
    return str(python if python.exists() else sys.executable)


def new_or_resume(session_id, name, mode, started):
    """Claude's arguments to create a session the first time, and to resume it after that.

    Always by its own ID. --continue could reopen another session in the same folder.
    """
    which = ["--resume", session_id] if started else ["--session-id", session_id, "-n", name]
    return which + ["--permission-mode", mode]


def start_message(folder, auto_answer):
    """What a session is told at each Start. folder is its relay folder, as a full path."""
    rules = os.path.join(os.path.dirname(folder), "ROUTING.md")
    message = f"First read {rules} and your {os.path.join(folder, STATE_FILE)}. {PROMPT}"
    return f"{message} {AUTO_ANSWER_PROMPT}" if auto_answer else message


def build_command(folder, session_name, mode, settings_file, close_file, auto_answer=False,
                  started=True):
    """The argument list for the session's window.

    session_window.ps1 takes a title and two files, and passes the rest on to claude.
    """
    if not valid_session_name(session_name):
        raise ValueError(f"invalid session name: {session_name!r}")
    if not started and not UUID_RE.fullmatch(session_name):
        raise ValueError(f"a new session needs a UUID: {session_name!r}")
    if mode not in PERMISSION_MODES:
        raise ValueError(f"permission mode not allowed: {mode!r}")
    name = os.path.basename(folder)
    claude_args = new_or_resume(session_name, name, mode, started)
    if auto_answer:
        claude_args += ["--disallowedTools", "AskUserQuestion"]
    # The message comes last, after --settings: a flag that takes a list would swallow it.
    claude_args += ["--settings", str(settings_file), start_message(folder, auto_answer)]
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(TOOL_DIR / "session_window.ps1"),
            f"Relay: {name}", str(settings_file), str(close_file)] + claude_args


def architect_problem(session_id, name, mode, prompt_file):
    """What's wrong with a project's architect settings, or None."""
    if not UUID_RE.fullmatch(session_id):
        return "architect_session_id isn't a valid UUID"
    if mode not in PERMISSION_MODES:
        return (f"architect_mode is {mode or 'empty'}, which isn't allowed: "
                f"use {', '.join(PERMISSION_MODES[:-1])} or {PERMISSION_MODES[-1]}")
    # PowerShell can't pass a double quote on safely, and a backslash can undo quoting.
    if (not 0 < len(name) <= 80 or not name.isprintable() or name.startswith("-")
            or '"' in name or "\\" in name):
        return ("architect_name needs 1 to 80 characters, without \" or \\, "
                "and can't start with -")
    if prompt_file and not os.path.isfile(prompt_file):
        return f"architect_prompt_file doesn't exist: {prompt_file}"
    return None


def architect_command(session_id, name, mode, prompt_file, started):
    """The claude command as a list: creates the session the first time, then resumes it."""
    problem = architect_problem(session_id, name, mode, prompt_file)
    if problem:
        raise ValueError(problem)
    command = ["claude"] + new_or_resume(session_id, name, mode, started)
    if prompt_file:
        command += ["--append-system-prompt-file", prompt_file]
    return command


def hook_settings(log_file, close_file, inbox, auto_answer=False):
    """Claude Code settings that add stop_hook.py to the session's own settings.

    inbox is the full path of the session's to_builder folder.
    """
    hook = {"type": "command", "command": python_exe(),
            "args": [str(TOOL_DIR / "stop_hook.py"), str(log_file), str(close_file)]
            + ([AUTO_ANSWER_ARG] if auto_answer else []) + [str(inbox)]}
    return {"hooks": {"Stop": [{"hooks": [hook]}]}}


def newest_log(logs_dir, session_name):
    """The path of the session's latest log file, or None."""
    pattern = re.compile(re.escape(session_name) + r"_\d{4}-\d\d-\d\d_\d{6}\.txt")
    try:
        names = [name for name in os.listdir(logs_dir) if pattern.fullmatch(name)]
    except OSError:
        return None
    return Path(logs_dir) / max(names) if names else None


class Run:
    """One session window and how it ended."""

    def __init__(self, session_name, process, started, close_file, job=None):
        self.session_name = session_name
        self.job = job  # number of the message that was waiting at the start
        self._close_file = close_file  # creating it closes the window
        self._process = process
        self._started = started
        self._finished = None  # when its end was first seen
        self._stopped = False

    @property
    def state(self):
        """'Running', 'Complete', 'Failed' or 'Stopped' (also by closing the window)."""
        code = self._process.poll()
        if code is None:
            return "Running"
        if self._finished is None:
            self._finished = time.time()
        if self._stopped or code == WINDOW_CLOSED:
            return "Stopped"
        return "Complete" if code == 0 else "Failed"

    @property
    def expired(self):
        """True if the run failed because Claude no longer has the conversation."""
        return self.state == "Failed" and self._process.poll() == SESSION_GONE

    def text(self):
        state = self.state
        if state == "Running":
            return f"Running {int((time.time() - self._started) // 60)}m"
        return f"{state} {time.strftime('%H:%M', time.localtime(self._finished))}"

    def stop(self):
        """Tell this run's window to close. Returns False if it had already ended.

        It still counts as running until the window is gone, about a second later.
        """
        if self.state != "Running":
            return False
        self._close_file.write_text("stop", encoding="utf-8")
        self._stopped = True
        return True


def job_state(run, waiting):
    """(state, text) for the run column, or ('', '').

    waiting is the number of the new message in to_builder, if any. It shows as
    Suspended, unless a run for that same message failed or was stopped: then that
    stays visible.
    """
    state = run.state if run else ""
    if state != "Running" and waiting is not None:
        if state in ("", "Complete") or waiting != run.job:
            return "Suspended", "Suspended"
    return state, run.text() if run else ""


class Launcher:
    """Starts runs and remembers the latest one for each relay folder."""

    def __init__(self, log_path, logs_dir, popen=subprocess.Popen):
        self.log_path = log_path
        self.logs_dir = Path(logs_dir)
        self._popen = popen
        self._runs = {}  # relay folder -> its latest Run
        self._architects = []  # (relay folder, session ID, process)

    def run_for(self, folder):
        """The latest run started for this relay folder, or None."""
        return self._runs.get(folder)

    def is_running(self, folder, session_name):
        """True if a run started here for this session is still going.

        Matches on either name, so editing STATE.md can't allow a second one.
        """
        return any(run.state == "Running"
                   and (folder == run_folder or session_name == run.session_name)
                   for run_folder, run in self._runs.items())

    def start(self, folder, session_name, work_folder, mode, job=None, auto_answer=False,
              started=True):
        """Open one session window. Returns False if one is still going.

        started says whether the session exists: if not, Claude creates it with this ID.

        Raises OSError if it can't be started, LogError if only launch_log.txt failed.
        """
        start_time = time.time()
        local = time.localtime(start_time)
        log_file = self.logs_dir / f"{session_name}_{time.strftime('%Y-%m-%d_%H%M%S', local)}.txt"
        settings_file = log_file.with_suffix(".json")
        close_file = log_file.with_suffix(".close")
        command = build_command(folder, session_name, mode, settings_file, close_file,
                                auto_answer, started)
        if self.is_running(folder, session_name):
            return False
        self.logs_dir.mkdir(exist_ok=True)
        inbox = os.path.join(folder, "to_builder")
        settings = json.dumps(hook_settings(log_file, close_file, inbox, auto_answer), indent=2)
        settings_file.write_text(settings, encoding="utf-8")
        try:
            process = self._popen(command, cwd=work_folder,
                                  creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError:
            settings_file.unlink(missing_ok=True)
            raise
        self._runs[folder] = Run(session_name, process, start_time, close_file, job)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", local)
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(f"{stamp}\t{session_name}\t{work_folder}\t{log_file.name}\n")
        except OSError as exc:
            raise LogError(str(exc)) from exc
        return True

    def architect_running(self, relay_dir, session_id):
        """True if an architect window started here is still open for this project."""
        self._architects = [a for a in self._architects if a[2].poll() is None]
        return any(relay_dir == r or session_id.lower() == i for r, i, _ in self._architects)

    def start_architect(self, relay_dir, session_id, command, repo_dir):
        """Open the architect's window and return its process, or None if one is open."""
        if self.architect_running(relay_dir, session_id):
            return None
        process = self._popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(TOOL_DIR / "architect_window.ps1")] + command[1:],
            cwd=repo_dir, creationflags=subprocess.CREATE_NEW_CONSOLE)
        self._architects.append((relay_dir, session_id.lower(), process))
        return process
