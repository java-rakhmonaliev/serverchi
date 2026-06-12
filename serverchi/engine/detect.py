"""Project detection: is this a deployable Django project, and what does it need?

Every failure raises DetectionError with a *fixable* message — the exact text
the user sees. Never a bare stack trace.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path


class DetectionError(Exception):
    """Deploy cannot continue. The message tells the user how to fix it."""


@dataclass
class ProjectInfo:
    root: Path  # directory containing manage.py (repo root or subdir)
    python_version: str
    wsgi_module: str  # e.g. "mysite.wsgi"
    env_vars_expected: list[str] = field(default_factory=list)  # from .env.example
    needs_database: bool = False
    warnings: list[str] = field(default_factory=list)


DEFAULT_PYTHON = "3.12"
SUPPORTED_PYTHONS = ("3.10", "3.11", "3.12", "3.13")


def detect_project(repo_root: Path, subdir: str | None = None) -> ProjectInfo:
    root = (repo_root / subdir).resolve() if subdir else repo_root
    if subdir and (not root.is_relative_to(repo_root) or not root.is_dir()):
        raise DetectionError(
            f"Subdirectory '{subdir}' does not exist in the repository.\n"
            "Check the path and try again with --dir=<path>."
        )

    _require_manage_py(root, repo_root)
    requirements = _require_requirements(root)
    info = ProjectInfo(
        root=root,
        python_version=_detect_python_version(root),
        wsgi_module=_find_wsgi_module(root),
    )

    if not re.search(r"^django[=<>~ \[]", requirements, re.IGNORECASE | re.MULTILINE) and not re.search(
        r"^django$", requirements, re.IGNORECASE | re.MULTILINE
    ):
        info.warnings.append(
            "manage.py found but Django is missing from requirements.txt — it may be "
            "incomplete. If the build fails, run: pip freeze > requirements.txt"
        )

    env_example = _find_env_example(root)
    if env_example:
        info.env_vars_expected = parse_env_example(env_example)

    info.needs_database = _needs_database(root, requirements, info.env_vars_expected)
    return info


def _require_manage_py(root: Path, repo_root: Path) -> None:
    if (root / "manage.py").is_file():
        return
    # Help the user find it if the project lives in a subdirectory.
    candidates = sorted(
        p.parent.relative_to(repo_root)
        for pattern in ("*/manage.py", "*/*/manage.py")
        for p in repo_root.glob(pattern)
        if ".venv" not in p.parts and "node_modules" not in p.parts
    )
    hint = (
        f"\n\nFound manage.py in '{candidates[0]}'. Try:\n"
        f"  serverchi deploy <url> --dir={candidates[0]}"
        if candidates
        else "\n\nIs your project in a subdirectory? Try:\n"
        "  serverchi deploy <url> --dir=<path-to-project>"
    )
    raise DetectionError(
        "Not a Django project.\n"
        "serverchi beta only supports Django projects and expected to find "
        "manage.py in the repo root." + hint
    )


def _require_requirements(root: Path) -> str:
    req = root / "requirements.txt"
    if req.is_file():
        return req.read_text(errors="replace")

    # Tailor the fix to the dependency tool they actually use.
    if (root / "poetry.lock").is_file() or (root / "uv.lock").is_file() or (
        root / "Pipfile"
    ).is_file():
        tool = (
            "poetry" if (root / "poetry.lock").is_file()
            else "uv" if (root / "uv.lock").is_file()
            else "pipenv"
        )
        export_cmd = {
            "poetry": "poetry export -f requirements.txt -o requirements.txt --without-hashes",
            "uv": "uv export --format requirements-txt > requirements.txt",
            "pipenv": "pipenv requirements > requirements.txt",
        }[tool]
        raise DetectionError(
            f"No requirements.txt found (this looks like a {tool} project).\n"
            "serverchi beta installs dependencies from requirements.txt. Export one:\n\n"
            f"  {export_cmd}\n"
            "  git add requirements.txt && git commit -m 'add requirements' && git push\n\n"
            "Then run: serverchi redeploy <app-name>"
        )

    raise DetectionError(
        "No requirements.txt found.\n"
        "serverchi needs a requirements.txt to install dependencies:\n\n"
        "  pip freeze > requirements.txt\n"
        "  git add requirements.txt && git commit -m 'add requirements' && git push\n\n"
        "Then run: serverchi redeploy <app-name>"
    )


def _detect_python_version(root: Path) -> str:
    for filename in (".python-version", "runtime.txt"):
        f = root / filename
        if f.is_file():
            raw = f.read_text().strip().splitlines()[0].strip()
            match = re.search(r"(\d+\.\d+)", raw)
            if match and match.group(1) in SUPPORTED_PYTHONS:
                return match.group(1)
    return DEFAULT_PYTHON


def _find_wsgi_module(root: Path) -> str:
    """Locate <package>/wsgi.py to build the gunicorn target '<package>.wsgi'."""
    candidates = sorted(
        p for p in root.glob("*/wsgi.py") if ".venv" not in p.parts and (p.parent / "settings.py").exists()
    ) or sorted(p for p in root.glob("*/wsgi.py") if ".venv" not in p.parts)
    if not candidates:
        raise DetectionError(
            "Could not find a wsgi.py in the project.\n"
            "serverchi runs Django apps with gunicorn and needs <project>/wsgi.py "
            "(created by django-admin startproject). Make sure it is committed."
        )
    return f"{candidates[0].parent.name}.wsgi"


def _find_env_example(root: Path) -> Path | None:
    for name in (".env.example", ".env.sample", ".env.template", "env.example"):
        f = root / name
        if f.is_file():
            return f
    return None


def parse_env_example(path: Path) -> list[str]:
    keys = []
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0].strip().removeprefix("export ").strip()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            keys.append(key)
    return keys


def _needs_database(root: Path, requirements: str, env_keys: list[str]) -> bool:
    if "DATABASE_URL" in env_keys:
        return True
    if re.search(r"^(psycopg|psycopg2|dj-database-url)", requirements, re.IGNORECASE | re.MULTILINE):
        return True
    return False
