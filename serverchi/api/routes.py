"""Control-plane API routes — the surface the serverchi CLI talks to."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from serverchi import jobs
from serverchi.db import get_session
from serverchi.engine import docker_ops
from serverchi.engine.database import drop_database
from serverchi.engine.names import InvalidAppName, name_from_repo_url, validate_name
from serverchi.models import App, AppStatus, Deployment, EnvVar
from serverchi.schemas import (
    AppDetailOut,
    AppOut,
    ConfigSetRequest,
    DeploymentOut,
    DeployRequest,
    mask_value,
)

router = APIRouter()


def _get_app(session: Session, name: str) -> App:
    app = session.scalar(select(App).where(App.name == name))
    if app is None or app.status == AppStatus.destroyed:
        raise HTTPException(status_code=404, detail=f"No app named '{name}'.")
    return app


def _app_detail(app: App) -> AppDetailOut:
    return AppDetailOut(
        **AppOut.model_validate(app).model_dump(),
        latest_deployment=(
            DeploymentOut.model_validate(app.deployments[-1]) if app.deployments else None
        ),
        env_vars={
            v.key: mask_value(v.key, v.value)
            for v in app.env_vars
            if not v.key.startswith("_SERVERCHI_")
        },
    )


@router.post("/apps", response_model=AppDetailOut, status_code=201)
def deploy(req: DeployRequest, session: Session = Depends(get_session)):
    try:
        name = validate_name(req.name or name_from_repo_url(req.repo_url))
    except InvalidAppName as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    app = session.scalar(select(App).where(App.name == name))
    if app is not None and app.status != AppStatus.destroyed:
        if app.repo_url != req.repo_url:
            raise HTTPException(
                status_code=409,
                detail=f"App name '{name}' is taken by another repository. "
                "Pick a different name with --name.",
            )
        # Same repo → treat as redeploy.
    else:
        if app is not None:
            session.delete(app)
            session.flush()
        app = App(name=name, repo_url=req.repo_url, subdir=req.subdir)
        session.add(app)
        session.flush()

    existing_keys = {v.key for v in app.env_vars}
    for key, value in req.env_vars.items():
        if key in existing_keys:
            next(v for v in app.env_vars if v.key == key).value = value
        else:
            session.add(EnvVar(app_id=app.id, key=key, value=value))
    if req.use_managed_db and "_SERVERCHI_USE_MANAGED_DB" not in existing_keys:
        session.add(EnvVar(app_id=app.id, key="_SERVERCHI_USE_MANAGED_DB", value="1"))

    deployment = Deployment(app_id=app.id)
    session.add(deployment)
    session.flush()
    session.commit()

    jobs.submit_deploy(app.id, deployment.id)
    session.refresh(app)
    return _app_detail(app)


@router.get("/apps", response_model=list[AppOut])
def list_apps(session: Session = Depends(get_session)):
    apps = session.scalars(
        select(App).where(App.status != AppStatus.destroyed).order_by(App.name)
    ).all()
    return [AppOut.model_validate(a) for a in apps]


@router.get("/apps/{name}", response_model=AppDetailOut)
def get_app(name: str, session: Session = Depends(get_session)):
    return _app_detail(_get_app(session, name))


@router.get("/apps/{name}/status", response_model=AppDetailOut)
def app_status(name: str, session: Session = Depends(get_session)):
    """Like GET /apps/{name}, but also reconciles status with Docker."""
    app = _get_app(session, name)
    if app.container_id and app.status in (AppStatus.running, AppStatus.crashed):
        try:
            state = docker_ops.container_state(docker_ops.get_client(), app.container_id)
            app.status = AppStatus.running if state == "running" else AppStatus.crashed
        except docker_ops.DockerOpsError:
            pass
    return _app_detail(app)


@router.get("/apps/{name}/logs")
def app_logs(name: str, tail: int = 200, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    if not app.container_id:
        raise HTTPException(status_code=409, detail="App has no container yet — deploy first.")
    try:
        logs = docker_ops.container_logs(docker_ops.get_client(), app.container_id, tail)
    except docker_ops.DockerOpsError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"logs": logs}


@router.get("/apps/{name}/deployments/latest", response_model=DeploymentOut)
def latest_deployment(name: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    if not app.deployments:
        raise HTTPException(status_code=404, detail="No deployments yet.")
    return DeploymentOut.model_validate(app.deployments[-1])


@router.post("/apps/{name}/redeploy", response_model=DeploymentOut, status_code=202)
def redeploy(name: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    deployment = Deployment(app_id=app.id)
    session.add(deployment)
    session.commit()
    jobs.submit_deploy(app.id, deployment.id)
    return DeploymentOut.model_validate(deployment)


@router.post("/apps/{name}/restart", response_model=AppOut)
def restart(name: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    if not app.container_id:
        raise HTTPException(status_code=409, detail="App has no container yet — deploy first.")
    try:
        docker_ops.restart_container(docker_ops.get_client(), app.container_id)
    except docker_ops.DockerOpsError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    app.status = AppStatus.running
    return AppOut.model_validate(app)


@router.post("/apps/{name}/stop", response_model=AppOut)
def stop(name: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    if app.container_id:
        try:
            docker_ops.stop_container(docker_ops.get_client(), app.container_id)
        except docker_ops.DockerOpsError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
    app.status = AppStatus.stopped
    return AppOut.model_validate(app)


@router.delete("/apps/{name}", status_code=204)
def destroy(name: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    try:
        docker_ops.destroy_app_resources(docker_ops.get_client(), app.name, app.image_tag)
    except docker_ops.DockerOpsError:
        pass  # Docker down — still mark destroyed; cleanup is idempotent on next start
    if app.managed_db_name and app.managed_db_user:
        drop_database(app.managed_db_name, app.managed_db_user)
    app.status = AppStatus.destroyed
    app.container_id = None


@router.put("/apps/{name}/config", response_model=AppDetailOut)
def config_set(name: str, req: ConfigSetRequest, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    current = {v.key: v for v in app.env_vars}
    for key, value in req.env_vars.items():
        if key in current:
            current[key].value = value
        else:
            session.add(EnvVar(app_id=app.id, key=key, value=value))
    session.flush()
    session.refresh(app)
    return _app_detail(app)


@router.get("/apps/{name}/config")
def config_list(name: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    return {
        v.key: mask_value(v.key, v.value)
        for v in app.env_vars
        if not v.key.startswith("_SERVERCHI_")
    }


@router.delete("/apps/{name}/config/{key}", status_code=204)
def config_unset(name: str, key: str, session: Session = Depends(get_session)):
    app = _get_app(session, name)
    for v in app.env_vars:
        if v.key == key:
            session.delete(v)
            return
    raise HTTPException(status_code=404, detail=f"'{key}' is not set on {name}.")
