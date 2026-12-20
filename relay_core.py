"""Read-only logic for the Relay Monitor.

Nothing here writes to the relay. Message files are only ever opened for
reading, and only their header (up to the first blank line) is read.
"""

import json
import os
import re
import time
from pathlib import Path

FOLDERS = ("to_architect", "to_builder")
SKIP_SESSIONS = {"_to_delete"}
TEMP_PREFIX = ".tmp_relay_monitor_"  # a folder relay_create.py is still filling
VALID_STATUSES = {"new", "read", "done"}
UNKNOWN = "?"

# A header longer than this, or a header line longer than this, counts as broken.
MAX_HEADER_LINES = 40
MAX_LINE_CHARS = 1000

MESSAGE_RE = re.compile(r"^(\d{4})_.*\.md$", re.IGNORECASE)

INTERVAL_MIN = 5
INTERVAL_MAX = 600
INTERVAL_DEFAULT = 30

QUIET_MIN = 1
QUIET_MAX = 24
QUIET_DEFAULT = 3
PICKED_UP = {"read", "done"}  # a to_builder message with these was picked up


# ---------------------------------------------------------------- headers

def read_status(path):
    """Return the header's status ('new', 'read' or 'done'), or '?'.

    Reads line by line and stops at the first blank line, so the body is
    never read. Any problem (missing header, a line that is not
    'key: value', no status line, unknown status, unreadable file)
    gives '?'.
    """
    try:
        status = None
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for count in range(MAX_HEADER_LINES + 1):
                line = f.readline(MAX_LINE_CHARS + 1)
                if line == "":  # end of file: header ended without a body
                    break
                if len(line) > MAX_LINE_CHARS:
                    return UNKNOWN
                line = line.strip()
                if line == "":
                    if count == 0:  # file starts with a blank line: no header
                        return UNKNOWN
                    break
                if count == MAX_HEADER_LINES:  # header never ended
                    return UNKNOWN
                key, sep, value = line.partition(":")
                if not sep or not key.strip():
                    return UNKNOWN
                if key.strip().lower() == "status":
                    status = value.strip().lower()
        return status if status in VALID_STATUSES else UNKNOWN
    except (OSError, ValueError):
        return UNKNOWN


# ---------------------------------------------------------------- messages

def file_times(path):
    """(created, modified) times of a file, or (None, None) if it can't be read."""
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return getattr(st, "st_birthtime", st.st_ctime), st.st_mtime


def list_messages(folder):
    """Message files in a folder as (number, path), sorted by number."""
    found = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return found
    for entry in entries:
        m = MESSAGE_RE.match(entry.name)
        if not m:
            continue
        try:
            if not entry.is_file():
                continue
        except OSError:
            continue
        found.append((m.group(1), Path(entry.path)))
    found.sort(key=lambda item: (int(item[0]), item[1].name))
    return found


def latest_message(folder):
    """(number, path) of the highest-numbered message, or None."""
    messages = list_messages(folder)
    return messages[-1] if messages else None


def count_new(folder):
    """How many messages in the folder have status 'new'."""
    return sum(1 for _, path in list_messages(folder) if read_status(path) == "new")


class FolderInfo:
    """What the window shows for one to_architect or to_builder folder."""

    def __init__(self, latest_number=None, latest_created=None,
                 latest_status=UNKNOWN, new_messages=(), latest_modified=None):
        self.latest_number = latest_number
        self.latest_created = latest_created
        # Modified time changes when the status is updated (e.g. marked read).
        self.latest_modified = latest_modified
        self.latest_status = latest_status
        # (number, file name) for every message with status 'new'
        self.new_messages = list(new_messages)

    @property
    def new_count(self):
        return len(self.new_messages)

    @property
    def waiting(self):
        """(number, file name) of the latest message with status 'new', or None."""
        return self.new_messages[-1] if self.new_messages else None


def scan_folder(folder):
    """Read one message folder. Reads headers only; never raises."""
    messages = list_messages(folder)
    new_messages = []
    statuses = {}
    for number, path in messages:
        status = read_status(path)
        statuses[path] = status
        if status == "new":
            new_messages.append((number, path.name))
    if not messages:
        return FolderInfo(new_messages=new_messages)
    number, path = messages[-1]
    created, modified = file_times(path)
    return FolderInfo(number, created, statuses[path], new_messages, modified)


# ---------------------------------------------------------------- sessions

def find_sessions(relay_dir):
    """Session folder names, sorted. Raises OSError if the relay is unreadable.

    A session is a subfolder with a to_architect or to_builder folder.
    _to_delete and folders that are still being made are always skipped.
    """
    names = []
    for entry in os.scandir(relay_dir):
        try:
            if (not entry.is_dir() or entry.name in SKIP_SESSIONS
                    or entry.name.startswith(TEMP_PREFIX)):
                continue
        except OSError:
            continue
        if any(os.path.isdir(os.path.join(entry.path, f)) for f in FOLDERS):
            names.append(entry.name)
    return sorted(names, key=str.lower)


class SessionInfo:
    def __init__(self, name, folders):
        self.name = name
        self.folders = folders  # folder name -> FolderInfo, or None if absent


def scan_session(relay_dir, name):
    """Scan one session's folders. Never raises."""
    folders = {}
    for folder in FOLDERS:
        path = os.path.join(relay_dir, name, folder)
        folders[folder] = scan_folder(path) if os.path.isdir(path) else None
    return SessionInfo(name, folders)


def scan_relay(relay_dir):
    """Scan every session. Raises OSError if the relay folder can't be read."""
    return [scan_session(relay_dir, name) for name in find_sessions(relay_dir)]


# ---------------------------------------------------------------- quiet

def quiet_hours(session, after_hours, now=None):
    """Whole hours a session has been quiet, or None if it isn't quiet.

    Quiet means: the latest to_builder message was picked up (status 'read'
    or 'done'; its modified time is the pickup time), no to_architect
    message was received after the pickup, and more than after_hours hours
    have passed since the pickup. A session whose latest to_builder message
    is still 'new' (or unknown), or that has no to_builder messages, is
    never quiet.
    """
    builder = session.folders.get("to_builder")
    if builder is None or builder.latest_number is None:
        return None
    if builder.latest_status not in PICKED_UP or builder.latest_modified is None:
        return None
    pickup = builder.latest_modified
    arch = session.folders.get("to_architect")
    if arch is not None and arch.latest_created is not None and arch.latest_created > pickup:
        return None  # a report came back after the pickup
    elapsed = (time.time() if now is None else now) - pickup
    if elapsed <= after_hours * 3600:
        return None
    return int(elapsed // 3600)


# ---------------------------------------------------------------- announcing

class Announcer:
    """Decides which new to_architect messages ring the bell, each only once.

    The first check only records what is already there; it announces nothing.
    """

    def __init__(self):
        self._seen = set()
        self._primed = False

    def check(self, sessions):
        """Return [(session, number)] not announced before."""
        fresh = []
        for session in sessions:
            info = session.folders.get("to_architect")
            if info is None:
                continue
            for number, filename in info.new_messages:
                key = (session.name, filename)
                if key in self._seen:
                    continue
                self._seen.add(key)
                fresh.append((session.name, number))
        if not self._primed:
            self._primed = True
            return []
        return fresh


# ---------------------------------------------------------------- settings

def clamp_interval(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return INTERVAL_DEFAULT
    return max(INTERVAL_MIN, min(INTERVAL_MAX, value))


def clamp_quiet_hours(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return QUIET_DEFAULT
    return max(QUIET_MIN, min(QUIET_MAX, value))


def load_settings(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    settings = {
        "interval_seconds": clamp_interval(data.get("interval_seconds", INTERVAL_DEFAULT)),
        "quiet_hours": clamp_quiet_hours(data.get("quiet_hours", QUIET_DEFAULT)),
    }
    if isinstance(data.get("project"), str):  # the project shown last
        settings["project"] = data["project"]
    return settings


def save_settings(path, settings):
    """Write settings.json in the tool folder (never in the relay)."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        return True
    except OSError:
        return False
