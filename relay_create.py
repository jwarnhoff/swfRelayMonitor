"""The only code that writes to a relay or project folder.

Four actions, each used only after a confirmation in the window. Three only add:
create a relay, add one line to a project's .gitignore, and create a session. The
fourth, Start fresh, changes the session_name line in one STATE.md. Nothing else that
already exists is changed, renamed, moved or deleted.
"""

import os
import re
import shutil
import uuid
from pathlib import Path

import relay_core as rc
import relay_folders as rf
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

def session_problem(relay, folder, session_name, work_folder, projects):
    """What's wrong with the New session fields, or None. session_name may be empty.

    The work folder can't be in use by a session of any of the projects.
    """
    if not SESSION_FOLDER_RE.fullmatch(folder):
        return f"Folder name: {SESSION_FOLDER_RULE}."
    if session_name and not rl.valid_session_name(session_name):
        return f"Session name or ID: {SESSION_NAME_RULE}."
    if not work_folder:
        return "Work folder: choose the folder the session runs in."
    target = os.path.join(relay, folder)
    if os.path.lexists(target):
        return f"{folder} already exists in this relay. Choose another name."
    uses, _ = rf.work_folders(projects)
    problem = rf.folder_problem(work_folder, target, uses)
    return f"Work folder: {problem}" if problem else None


def create_session(relay, folder, session_name, work_folder, projects, started_sessions):
    """Create a session folder with its two inboxes and STATE.md.

    Without a session_name it gets a new ID, and the first Start creates that session.
    """
    target = Path(relay) / folder
    if os.path.lexists(target):
        raise FileExistsError(f"{folder} already exists in this relay")
    problem = session_problem(relay, folder, session_name, work_folder, projects)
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


def _with_session_name(data, old_id, new_id):
    """STATE.md's bytes with another ID in the session_name line that read_state uses.

    Raises ValueError if that line doesn't have old_id.
    """
    lines = data.splitlines(keepends=True)
    found = None
    for i, line in enumerate(lines[:rc.MAX_HEADER_LINES]):
        text = line.decode("utf-8", errors="replace").removeprefix("\ufeff")
        if not text.strip():
            break
        key, _, value = text.partition(":")
        if key.strip().lower() == "session_name":
            found = i, value.strip()
    if found is None or found[1] != old_id:
        raise ValueError(f"the session_name line in {rl.STATE_FILE} has changed")
    line = lines[found[0]]
    line_end = line[len(line.rstrip(b"\r\n")):]
    lines[found[0]] = line[:line.index(b":") + 1] + b" " + new_id.encode() + line_end
    return b"".join(lines)


def start_fresh(state_file, old_id, started_sessions):
    """Give a session whose conversation is gone a new ID, and return that ID.

    Changes only the session_name line. The next Start creates the session.
    """
    state_file = Path(state_file)
    new_id = str(uuid.uuid4())
    data = _with_session_name(state_file.read_bytes(), old_id, new_id)
    started_sessions.add(new_id)
    # In one step, so a failure can't leave half a file.
    temp = state_file.with_name(f"{rc.TEMP_PREFIX}{uuid.uuid4().hex}")
    try:
        temp.write_bytes(data)
        os.replace(temp, state_file)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return new_id


def whos_who_line(folder):
    """The row for the "Who's who" table in ROUTING.md. The architect adds it."""
    return (f"| `{folder}` (<describe the session>) | `{folder}/to_builder/` | "
            f"`{folder}/to_architect/` |")
