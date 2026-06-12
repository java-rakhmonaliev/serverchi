"""Provision isolated databases for apps on serverchi's shared Postgres.

Beta model: one Postgres instance, one database + one user per app.
Requires SERVERCHI_MANAGED_PG_ADMIN_DSN and the 'psycopg' package.
"""

import re
import secrets

from serverchi.config import settings


class DatabaseProvisionError(Exception):
    pass


def _ident(raw: str) -> str:
    """App names are validated DNS labels; convert to a safe SQL identifier."""
    ident = re.sub(r"[^a-z0-9_]", "_", raw.lower())
    if not re.match(r"^[a-z_][a-z0-9_]*$", ident):
        raise DatabaseProvisionError(f"Cannot derive a database name from '{raw}'.")
    return ident


def provision_database(app_name: str) -> tuple[str, str, str, str]:
    """Create <app>_db and <app>_user. Returns (db, user, password, database_url).

    Idempotent: safe to call again for the same app (rotates the password).
    """
    if not settings.managed_pg_admin_dsn:
        raise DatabaseProvisionError(
            "Managed databases are not configured on this serverchi instance.\n"
            "Either set SERVERCHI_MANAGED_PG_ADMIN_DSN on the server, or deploy "
            "with your own DATABASE_URL:  serverchi config set <app> DATABASE_URL=..."
        )
    try:
        import psycopg
    except ImportError as exc:
        raise DatabaseProvisionError(
            "The 'psycopg' package is required for managed databases: pip install 'psycopg[binary]'"
        ) from exc

    db_name = f"{_ident(app_name)}_db"
    db_user = f"{_ident(app_name)}_user"
    password = secrets.token_urlsafe(24)

    with psycopg.connect(settings.managed_pg_admin_dsn, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (db_user,)
        ).fetchone()
        if exists:
            conn.execute(
                psycopg.sql.SQL("ALTER USER {} WITH PASSWORD {}").format(
                    psycopg.sql.Identifier(db_user), psycopg.sql.Literal(password)
                )
            )
        else:
            conn.execute(
                psycopg.sql.SQL("CREATE USER {} WITH PASSWORD {}").format(
                    psycopg.sql.Identifier(db_user), psycopg.sql.Literal(password)
                )
            )
        db_exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)
        ).fetchone()
        if not db_exists:
            conn.execute(
                psycopg.sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    psycopg.sql.Identifier(db_name), psycopg.sql.Identifier(db_user)
                )
            )

    url = f"postgres://{db_user}:{password}@{settings.managed_pg_app_host}:5432/{db_name}"
    return db_name, db_user, password, url


def drop_database(db_name: str, db_user: str) -> None:
    if not settings.managed_pg_admin_dsn:
        return
    try:
        import psycopg
    except ImportError:
        return
    with psycopg.connect(settings.managed_pg_admin_dsn, autocommit=True) as conn:
        conn.execute(
            psycopg.sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                psycopg.sql.Identifier(db_name)
            )
        )
        conn.execute(
            psycopg.sql.SQL("DROP USER IF EXISTS {}").format(psycopg.sql.Identifier(db_user))
        )
