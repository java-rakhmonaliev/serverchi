"""Shallow-clone user repositories into the workspace."""

import shutil
import subprocess
from pathlib import Path

from serverchi.config import settings


class CloneError(Exception):
    pass


def clone_repo(repo_url: str, app_name: str) -> Path:
    """Clone (shallow, single branch) into workspace/<app_name>. Returns repo root."""
    dest = settings.work_dir / app_name
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    result = subprocess.run(
        ["git", "clone", "--depth", "1", "--single-branch", repo_url, str(dest)],
        capture_output=True,
        text=True,
        timeout=120,
        env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"},
    )
    if result.returncode != 0:
        raise CloneError(
            f"Could not clone {repo_url}.\n"
            f"{result.stderr.strip()}\n\n"
            "Check that the URL is correct and the repository is public."
        )
    return dest
