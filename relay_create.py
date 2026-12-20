"""The only code that writes to a relay or project folder.

Three actions, each used only after a confirmation in the window: create a relay,
add one line to a project's .gitignore, and create a session. They only add.
Nothing that already exists is changed, renamed, moved or deleted.
"""

import os
import re
import shutil
import uuid
from pathlib import Path

import relay_core as rc
import relay_launch as rl

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
RULE_FILES = ("ROUTING.md", "ARCHITECT.md", "ARCHITECT_STATE.md")
RELAY_NAME = "_relay"
GITIGNORE_LINE = "_relay/*/"

SESSION_FOLDER_RE = re.compile(r"_[a-z0-9_]{1,40}_session")
SESSION_FOLDER_RULE = ("starts with _, ends with _session, and has 1 to 40 small letters, "
                       "digits or _ in between")
SESSION_NAME_RULE = "1 to 64 letters, digits, _ or -, not starting with -"


def _write(path, text):
    with open(path, "x", encoding="utf-8") as f:  # never overwrites
        f.write(text)


def _create_folder(target, fill_in):
    """Create a folder in one step: fill a temporary one next to it, then rename it.

    If anything fails, only that temporary folder is removed.
    """
    if os.path.lexists(target):
        raise FileExistsError(f"{target} already exists")
    temp = target.parent / f"{rc.TEMP_PREFIX}{uuid.uuid4().hex}"
    temp.mkdir()
    try:
        fill_in(temp)
        os.rename(temp, target)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


# ---------------------------------------------------------------- a new relay

def fill(text, project_name, relay_path):
    """Fill in the two placeholders, in one pass."""
    values = {"PROJECT_NAME": project_name, "RELAY_PATH": str(relay_path)}
    return re.sub(r"\{\{(PROJECT_NAME|RELAY_PATH)\}\}", lambda m: values[m.group(1)], text)


def create_relay(project_dir, project_name, templates_dir=TEMPLATES_DIR):
    """Create <project_dir>/_relay with the three rule files. Returns its path."""
    relay = Path(project_dir) / RELAY_NAME
    texts = {name: fill((Path(templates_dir) / name).read_text(encoding="utf-8"),
                        project_name, relay)
             for name in RULE_FILES}

    def fill_in(folder):
        for name, text in texts.items():
            _write(folder / name, text)
    _create_folder(relay, fill_in)
    return relay


def architect_start_line(relay):
    return f'Read {Path(relay) / "ARCHITECT.md"} and follow its "First time" steps.'


def _gitignore_bytes(project_dir):
    try:
        return (Path(project_dir) / ".gitignore").read_bytes()
    except FileNotFoundError:
        return b""


def gitignore_state(project_dir):
    """'not git', 'present' (the line is there) or 'missing'."""
    if not (Path(project_dir) / ".git").exists():  # a folder, or a file in a worktree
        return "not git"
    lines = _gitignore_bytes(project_dir).splitlines()
    return "present" if GITIGNORE_LINE.encode() in lines else "missing"


def add_gitignore_line(project_dir):
    """Append the relay line to .gitignore, unless it's already there."""
    data = _gitignore_bytes(project_dir)
    if b"\0" in data:
        raise OSError(".gitignore isn't plain text (UTF-16?), so it wasn't changed")
    if GITIGNORE_LINE.encode() in data.splitlines():
        return
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    start = newline if data and not data.endswith(b"\n") else b""
    with open(Path(project_dir) / ".gitignore", "ab") as f:
        f.write(start + GITIGNORE_LINE.encode() + newline)


# ---------------------------------------------------------------- a new session

def session_problem(relay, folder, session_name, work_folder):
    """What's wrong with the New session fields, or None. session_name may be empty."""
    if not SESSION_FOLDER_RE.fullmatch(folder):
        return f"Folder name: {SESSION_FOLDER_RULE}."
    if session_name and not rl.valid_session_name(session_name):
        return f"Session name or ID: {SESSION_NAME_RULE}."
    if not os.path.isabs(work_folder) or not os.path.isdir(work_folder):
        return "Work folder: choose a folder that exists."
    if os.path.lexists(os.path.join(relay, folder)):
        return f"{folder} already exists in this relay. Choose another name."
    return None


def create_session(relay, folder, session_name, work_folder, started_sessions):
    """Create a session folder with its two inboxes and STATE.md.

    Without a session_name it gets a new ID, and the first Start creates that session.
    """
    target = Path(relay) / folder
    if os.path.lexists(target):
        raise FileExistsError(f"{folder} already exists in this relay")
    problem = session_problem(relay, folder, session_name, work_folder)
    if problem:
        raise ValueError(problem)
    if not session_name:
        session_name = str(uuid.uuid4())
        # First, because without this the first Start would try to resume it.
        started_sessions.add(session_name)

    def fill_in(temp):
        for name in rc.FOLDERS:
            (temp / name).mkdir()
        _write(temp / rl.STATE_FILE,
               f"session_name: {session_name}\nwork_folder: {work_folder}\n\n"
               "Created by the Relay Monitor's New session button. The builder rewrites this "
               "file at each stop report; it keeps these two header lines.\n")
    _create_folder(target, fill_in)


def whos_who_line(folder):
    """The row for the "Who's who" table in ROUTING.md. The architect adds it."""
    return (f"| `{folder}` (<describe the session>) | `{folder}/to_builder/` | "
            f"`{folder}/to_architect/` |")
