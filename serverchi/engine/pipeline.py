"""The deploy pipeline: clone → detect → resolve env → build → run.

Runs inside a worker thread. All progress is written to the Deployment row so
the API/CLI can stream it. User-facing failures raise DeployFailed with a
fixable message; anything else is a serverchi bug and is logged as such.
"""

import secrets as pysecrets
import shutil
from datetime import datetime, timezone

from serverchi.config import settings
from serverchi.db import session_scope
from serverchi.engine import database, docker_ops, git
from serverchi.engine.detect import DetectionError, detect_project
from serverchi.engine.dockerfile import write_dockerfile
from serverchi.models import App, AppStatus, Deployment, DeploymentStatus, EnvVar


class DeployFailed(Exception):
    pass


def run_deploy(app_id: int, deployment_id: int) -> None:
    try:
        _deploy(app_id, deployment_id)
    except (DeployFailed, DetectionError, git.CloneError, docker_ops.DockerOpsError,
            database.DatabaseProvisionError) as exc:
        _finish(app_id, deployment_id, error=str(exc))
    except Exception as exc:  # serverchi bug — still must not vanish silently
        _finish(app_id, deployment_id, error=f"Internal serverchi error: {exc!r}")


def _deploy(app_id: int, deployment_id: int) -> None:
    with session_scope() as session:
        app = session.get(App, app_id)
        repo_url, app_name, subdir = app.repo_url, app.name, app.subdir
        use_managed_db = app.managed_db_name is not None or any(
            v.key == "_SERVERCHI_USE_MANAGED_DB" for v in app.env_vars
        )

    _log(deployment_id, "Cloning repository...", status=DeploymentStatus.cloning)
    repo_root = git.clone_repo(repo_url, app_name)

    _log(deployment_id, "Detecting project type...", status=DeploymentStatus.detecting)
    info = detect_project(repo_root, subdir)
    _log(deployment_id, f"Django detected (python {info.python_version}, wsgi: {info.wsgi_module})")
    for warning in info.warnings:
        _log(deployment_id, f"⚠ {warning}")

    env = _resolve_env(app_id, app_name, info, use_managed_db, deployment_id)

    _log(deployment_id, "Building image...", status=DeploymentStatus.building)
    client = docker_ops.get_client()
    image_tag = f"serverchi/{app_name}:latest"
    dockerfile = write_dockerfile(info, settings.container_port)
    for line in docker_ops.build_image(client, info.root, dockerfile.name, image_tag):
        _log(deployment_id, f"  {line}")

    _log(deployment_id, "Starting container...", status=DeploymentStatus.starting)
    container_id = docker_ops.run_container(client, app_name, image_tag, env)

    with session_scope() as session:
        app = session.get(App, app_id)
        app.container_id = container_id
        app.image_tag = image_tag
        app.status = AppStatus.running
        url = app.url

    shutil.rmtree(repo_root, ignore_errors=True)
    _log(deployment_id, f"🚀 Live at {url}", status=DeploymentStatus.succeeded, finished=True)


def _resolve_env(
    app_id: int, app_name: str, info, use_managed_db: bool, deployment_id: int
) -> dict[str, str]:
    """Merge stored env vars with auto-generated ones; persist what we generate
    so redeploys reuse the same SECRET_KEY and DATABASE_URL."""
    with session_scope() as session:
        app = session.get(App, app_id)
        env = {v.key: v.value for v in app.env_vars if not v.key.startswith("_SERVERCHI_")}

        if "SECRET_KEY" not in env:
            env["SECRET_KEY"] = pysecrets.token_urlsafe(50)
            session.add(EnvVar(app_id=app_id, key="SECRET_KEY", value=env["SECRET_KEY"]))
            _log(deployment_id, "SECRET_KEY: (auto-generated) ✓")

        if "DATABASE_URL" not in env and (use_managed_db or info.needs_database):
            if settings.managed_pg_admin_dsn:
                db, user, password, url = database.provision_database(app_name)
                env["DATABASE_URL"] = url
                app.managed_db_name, app.managed_db_user, app.managed_db_password = (
                    db, user, password,
                )
                session.add(EnvVar(app_id=app_id, key="DATABASE_URL", value=url))
                _log(deployment_id, f"Provisioned managed database '{db}' ✓")
            elif use_managed_db:
                raise DeployFailed(
                    "This serverchi instance has no managed Postgres configured.\n"
                    "Bring your own database instead:\n"
                    f"  serverchi config set {app_name} DATABASE_URL=postgres://...\n"
                    "  serverchi redeploy " + app_name
                )
            else:
                _log(
                    deployment_id,
                    "⚠ Project looks like it needs a database but no DATABASE_URL is set. "
                    f"If it crashes: serverchi config set {app_name} DATABASE_URL=...",
                )

        missing = [k for k in info.env_vars_expected if k not in env]
        if missing:
            _log(
                deployment_id,
                f"⚠ .env.example lists variables that are not set: {', '.join(missing)}. "
                f"Set them with: serverchi config set {app_name} KEY=VALUE",
            )

    # Helps apps whose settings read hosts from the environment; harmless otherwise.
    host = f"{app_name}.{settings.base_domain}"
    env.setdefault("ALLOWED_HOSTS", f"{host},localhost")
    env.setdefault("DJANGO_ALLOWED_HOSTS", f"{host},localhost")
    env.setdefault("CSRF_TRUSTED_ORIGINS", f"https://{host},http://{host}")
    return env


def _log(
    deployment_id: int,
    line: str,
    status: DeploymentStatus | None = None,
    finished: bool = False,
) -> None:
    with session_scope() as session:
        deployment = session.get(Deployment, deployment_id)
        deployment.log = (deployment.log or "") + line + "\n"
        if status is not None:
            deployment.status = status
        if finished:
            deployment.finished_at = datetime.now(timezone.utc)


def _finish(app_id: int, deployment_id: int, error: str) -> None:
    with session_scope() as session:
        deployment = session.get(Deployment, deployment_id)
        deployment.status = DeploymentStatus.failed
        deployment.error = error
        deployment.log = (deployment.log or "") + f"\n✗ Deploy failed.\n{error}\n"
        deployment.finished_at = datetime.now(timezone.utc)
        app = session.get(App, app_id)
        if app.status != AppStatus.running:
            app.status = AppStatus.crashed if app.container_id else AppStatus.new
