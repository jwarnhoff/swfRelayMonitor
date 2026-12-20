"""Machine-specific settings, read from .env in the repository root.

A real environment variable with the same name takes priority over .env.
"""

import os
from pathlib import Path

KEYS = ("RELAY_DIR", "CLAUDE_PERMISSION_MODE", "AUTO_ANSWER")
PERMISSION_MODE_DEFAULT = "acceptEdits"
AUTO_ANSWER_DEFAULT = "on"


def read_env(path):
    """The known KEY=VALUE settings in a .env file; empty if it can't be read."""
    values = {}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                key, _, value = line.partition("=")
                key, value = key.strip(), value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                if key in KEYS:
                    values[key] = value
    except (OSError, ValueError):
        return {}
    return values


def _setting(key, env_path, environ):
    return {**read_env(env_path), **environ}.get(key, "").strip()


def relay_dir(env_path, environ=os.environ):
    """The relay folder as a full path, or '' if it isn't set.

    A relative path is resolved against the folder .env is in (the repository
    root), not the current folder.
    """
    value = _setting("RELAY_DIR", env_path, environ)
    if not value:
        return ""
    return os.path.normpath(Path(env_path).parent / value)


def permission_mode(env_path, environ=os.environ):
    """The permission mode for runs, as written. It may not be an allowed one."""
    return _setting("CLAUDE_PERMISSION_MODE", env_path, environ) or PERMISSION_MODE_DEFAULT


def auto_answer(env_path, environ=os.environ):
    """'on' or 'off', in lower case. Anything else is returned too, to be refused."""
    return _setting("AUTO_ANSWER", env_path, environ).lower() or AUTO_ANSWER_DEFAULT
