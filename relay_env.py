"""Machine-specific settings, read from .env in the repository root.

A real environment variable with the same name takes priority over .env.
"""

import os
from pathlib import Path

KEYS = ("RELAY_DIR",)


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


def relay_dir(env_path, environ=os.environ):
    """The relay folder as a full path, or '' if it isn't set.

    A relative path is resolved against the folder .env is in (the repository
    root), not the current folder.
    """
    value = {**read_env(env_path), **environ}.get("RELAY_DIR", "").strip()
    if not value:
        return ""
    return os.path.normpath(Path(env_path).parent / value)
