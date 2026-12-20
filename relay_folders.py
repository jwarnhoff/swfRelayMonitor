"""The two checks on a session's work folder. Read-only; never runs git.

1. It's a git checkout root: the main checkout (.git is a folder) or a worktree (.git is
   a file). In the folder that holds the worktrees, a session would be on no branch.
2. No other session uses it, in any project. Two sessions in one folder would edit the
   same files on the same branch.
"""

import os
from dataclasses import dataclass

import relay_core as rc
import relay_launch as rl


@dataclass(frozen=True)
class Use:
    """One session and its work folder. The two paths are normalised, to compare them."""
    work_folder: str
    session_path: str
    session: str
    project: str


def checkout_problem(folder):
    """Check 1: why a folder isn't a git checkout root, or None if it is."""
    if not os.path.isabs(folder):
        return f"{folder} isn't a full path."
    if not os.path.isdir(folder):
        return f"{folder} isn't a folder that exists."
    if not os.path.exists(os.path.join(folder, ".git")):
        return (f"{folder} isn't a git checkout: it has no .git. Pick the worktree folder "
                "itself, for example …\\antigravity_branches\\<branch>, not the folder that "
                "holds the worktrees.")
    return None


def _normalise(path):
    """One spelling for each folder: resolved, no trailing separator, no case on Windows."""
    try:
        path = os.path.realpath(path)
    except (OSError, ValueError):
        path = os.path.normpath(path)
    return os.path.normcase(path)


def work_folders(projects):
    """(uses, notes): every session's work folder in all projects, and what was skipped."""
    uses, notes = [], []
    for project in projects:
        try:
            sessions = rc.find_sessions(project.relay_dir)
        except (OSError, ValueError):
            notes.append(f"The relay of {project.name} can't be read, so its work folders "
                         f"weren't checked: {project.relay_dir}")
            continue
        for session in sessions:
            path = os.path.join(project.relay_dir, session)
            state_file = os.path.join(path, rl.STATE_FILE)
            state = rl.read_state(state_file)
            if state is None:
                if os.path.lexists(state_file):
                    notes.append(f"{state_file} can't be read, so its work folder wasn't "
                                 "checked.")
            elif os.path.isabs(state["work_folder"]):
                uses.append(Use(_normalise(state["work_folder"]), _normalise(path), session,
                                project.name))
    return uses, notes


def owner_problem(folder, session_path, uses):
    """Check 2: which other session already uses a folder, or None.

    session_path is the relay folder of the session being checked, which is ignored.
    """
    folder_key, own_path = _normalise(folder), _normalise(session_path)
    for use in uses:
        if use.work_folder == folder_key and use.session_path != own_path:
            return (f"{folder} is already the work folder of {use.session} in project "
                    f"{use.project}.")
    return None


def folder_problem(folder, session_path, uses):
    """Both checks: what's wrong with a session's work folder, or None."""
    return checkout_problem(folder) or owner_problem(folder, session_path, uses)
