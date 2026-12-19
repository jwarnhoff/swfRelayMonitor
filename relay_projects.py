"""The list of projects the monitor can switch between, in projects.json.

projects.json is a list of {"name", "relay_dir", "repo_dir" (optional)}. If it's
missing or empty, RELAY_DIR from .env is used as a single project, "default".
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path

import relay_core as rc
import relay_env

DEFAULT_NAME = "default"
NAME_MAX = 60


class RegistryError(Exception):
    """projects.json can't be read or changed, or a project can't be added."""


@dataclass(frozen=True)
class Project:
    name: str
    relay_dir: str  # a full path
    repo_dir: str = ""  # a full path, or '' if it isn't set
    from_env: bool = False  # RELAY_DIR in .env, not an entry in projects.json


def read_entries(path):
    """The entries as written. Raises RegistryError if the file is broken."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        entries = json.loads(text) if text.strip() else []
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise RegistryError(f"projects.json can't be read: {exc}") from exc
    if not isinstance(entries, list):
        raise RegistryError("projects.json can't be used: it should be a list, "
                            "as in projects.example.json")
    return entries


def _project(entry, folder):
    """A Project from one entry, or None if a name or relay_dir is missing."""
    if not isinstance(entry, dict):
        return None
    values = [entry.get(key, "") for key in ("name", "relay_dir", "repo_dir")]
    if not all(isinstance(value, str) for value in values):
        return None
    name, relay_dir, repo_dir = (value.strip() for value in values)
    if not name or not relay_dir:
        return None
    return Project(name, os.path.normpath(folder / relay_dir),
                   os.path.normpath(folder / repo_dir) if repo_dir else "")


def load_projects(path, env_path, environ=os.environ):
    """(projects, problem). problem is None, or what's wrong with projects.json."""
    problem = None
    projects = []
    try:
        entries = read_entries(path)
    except RegistryError as exc:
        entries, problem = [], str(exc)
    names = set()
    for entry in entries:
        project = _project(entry, Path(path).parent)
        if project and project.name.casefold() not in names:
            names.add(project.name.casefold())
            projects.append(project)
    if len(projects) < len(entries):
        problem = (f"projects.json: skipped {len(entries) - len(projects)} of {len(entries)} "
                   "entries. Each needs its own name and a relay_dir.")
    if not entries:
        relay_dir = relay_env.relay_dir(env_path, environ)
        if relay_dir:
            projects = [Project(DEFAULT_NAME, relay_dir, from_env=True)]
    return projects, problem


def name_problem(name, projects):
    """Why a new project can't have this name, or None."""
    name = name.strip()
    if not name or len(name) > NAME_MAX or not name.isprintable():
        return f"A project name needs 1 to {NAME_MAX} characters, on one line."
    if name.casefold() in (project.name.casefold() for project in projects):
        return f"There's already a project named {name}."
    return None


def add_project(path, env_path, name, relay_dir, repo_dir="", environ=os.environ):
    """Add a project to projects.json. The other entries stay as written."""
    entries = read_entries(path)
    projects, _ = load_projects(path, env_path, environ)
    problem = name_problem(name, projects)
    if problem:
        raise RegistryError(problem)
    if not entries:
        # Once projects.json has entries, RELAY_DIR isn't used: keep that project too.
        entries = [{"name": p.name, "relay_dir": p.relay_dir} for p in projects]
    entry = {"name": name.strip(), "relay_dir": str(relay_dir)}
    if repo_dir:
        entry["repo_dir"] = str(repo_dir)
    temp = Path(path).with_suffix(".json.tmp")
    try:
        temp.write_text(json.dumps(entries + [entry], indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        os.replace(temp, path)
    except OSError as exc:
        raise RegistryError(f"projects.json can't be saved: {exc}") from exc


def find_by_relay(projects, relay_dir):
    """The project that uses this relay folder, or None."""
    def same(folder):
        return os.path.normcase(os.path.normpath(folder))
    return next((p for p in projects if same(p.relay_dir) == same(relay_dir)), None)


def is_relay(folder):
    """True if the folder has a ROUTING.md or at least one session folder."""
    if os.path.isfile(os.path.join(folder, "ROUTING.md")):
        return True
    try:
        return bool(rc.find_sessions(folder))
    except OSError:
        return False


def find_relay(folder):
    """The relay at this folder, or at its _relay subfolder, or None."""
    for candidate in (os.path.normpath(folder), os.path.join(os.path.normpath(folder), "_relay")):
        if is_relay(candidate):
            return candidate
    return None
