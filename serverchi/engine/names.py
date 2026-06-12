"""App-name derivation and validation.

App names become subdomains ({name}.serverchi.uz), so they must be valid
DNS labels and must not collide with infrastructure names.
"""

import re
from urllib.parse import urlparse

RESERVED_NAMES = {
    "www", "api", "app", "admin", "mail", "smtp", "imap", "ftp", "ns1", "ns2",
    "traefik", "dashboard", "status", "docs", "blog", "serverchi", "postgres",
    "db", "redis", "static", "cdn", "assets",
}

_VALID_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


class InvalidAppName(ValueError):
    pass


def slugify(raw: str) -> str:
    slug = raw.strip().lower()
    slug = re.sub(r"[_\s]+", "-", slug)
    slug = re.sub(r"[^a-z0-9-]", "", slug)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    return slug[:63]


def name_from_repo_url(repo_url: str) -> str:
    path = urlparse(repo_url).path
    repo = path.rstrip("/").split("/")[-1]
    if repo.endswith(".git"):
        repo = repo[: -len(".git")]
    return slugify(repo)


def validate_name(name: str) -> str:
    if not _VALID_NAME.match(name):
        raise InvalidAppName(
            f"'{name}' is not a valid app name. Use lowercase letters, digits and "
            "hyphens (max 63 chars, cannot start or end with a hyphen)."
        )
    if name in RESERVED_NAMES:
        raise InvalidAppName(f"'{name}' is reserved. Pick another name with --name.")
    return name
