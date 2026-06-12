"""Application settings, loaded from environment / .env file."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SERVERCHI_", env_file=".env", extra="ignore")

    # Where deployed apps are reachable: {app}.{base_domain}
    # "localhost" works out of the box with Traefik for local dev.
    base_domain: str = "localhost"

    # Control-plane database (tracks apps/deployments, NOT user app data).
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'serverchi.db'}"

    # Working area for clones and build contexts.
    work_dir: Path = PROJECT_ROOT / "workspace"

    # Docker
    docker_network: str = "serverchi"  # network shared with Traefik
    container_port: int = 8000  # port gunicorn listens on inside app containers
    build_timeout_seconds: int = 600
    app_memory_limit: str = "512m"
    app_cpu_quota: float = 1.0  # CPUs per app container
    app_pids_limit: int = 256

    # Managed Postgres for user apps (optional; if unset, users must bring
    # their own DATABASE_URL). Admin DSN used to CREATE DATABASE/USER.
    managed_pg_admin_dsn: str | None = None
    # Hostname app containers use to reach the managed Postgres.
    managed_pg_app_host: str = "serverchi-postgres"

    # Optional shared-secret auth for the API. If set, requests must send
    # "Authorization: Bearer <token>".
    api_token: str | None = None

    api_host: str = "127.0.0.1"
    api_port: int = 8585


settings = Settings()
