"""What the pre-flight panel shows about a waiting job. Read-only; never runs git."""

import itertools
from dataclasses import dataclass
from pathlib import Path

import relay_core as rc

BODY_LINES = 20
HEADER_FIELDS = ("from", "sent", "type", "re")


@dataclass(frozen=True)
class Job:
    header: dict  # lower-case keys
    body: str  # the first lines only


def read_job(path):
    """A message's header and the first 20 lines of its body, or None if unreadable."""
    header = {}
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in itertools.islice(f, rc.MAX_HEADER_LINES):
                if not line.strip():
                    break
                key, sep, value = line.partition(":")
                if sep:
                    header[key.strip().lower()] = value.strip()
            body = [line.rstrip("\n")[:rc.MAX_LINE_CHARS]
                    for line in itertools.islice(f, BODY_LINES)]
    except OSError:
        return None
    return Job(header, "\n".join(body))


def job_line(number, job):
    """The message's number and main header fields on one line."""
    return "   ".join([f"#{number}"] + [f"{field}: {job.header.get(field) or rc.UNKNOWN}"
                                        for field in HEADER_FIELDS])


def branch(work_folder):
    """The branch checked out in a folder, read from its .git folder or file."""
    git = Path(work_folder) / ".git"
    if not git.exists():
        return "not a git folder"
    try:
        if git.is_file():  # a worktree: the file says where its git data is
            key, _, value = git.read_text(encoding="utf-8").partition(":")
            if key.strip() != "gitdir":
                return "unknown branch"
            git = Path(work_folder) / value.strip()
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return "unknown branch"
    if not head.startswith("ref:"):
        return f"detached {head[:8]}"
    name = head.removeprefix("ref:").strip()
    # Git's reftable format keeps the real branch elsewhere and puts .invalid here.
    if not name.startswith("refs/heads/") or name == "refs/heads/.invalid":
        return "unknown branch"
    return name.removeprefix("refs/heads/")
