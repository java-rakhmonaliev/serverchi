"""Build images and run app containers via the Docker SDK.

Every user container gets: Traefik routing labels, hard resource limits,
and its own network shared only with Traefik (user code is untrusted).
"""

from collections.abc import Iterator
from pathlib import Path

import docker
from docker.errors import APIError, BuildError, ImageNotFound, NotFound

from serverchi.config import settings


class DockerOpsError(Exception):
    pass


def get_client() -> docker.DockerClient:
    try:
        client = docker.from_env()
        client.ping()
        return client
    except Exception as exc:
        raise DockerOpsError(
            "Cannot reach the Docker daemon. Is Docker running on the host?"
        ) from exc


def ensure_network(client: docker.DockerClient, name: str) -> None:
    try:
        client.networks.get(name)
    except NotFound:
        client.networks.create(name, driver="bridge")


def build_image(
    client: docker.DockerClient, context: Path, dockerfile: str, tag: str
) -> Iterator[str]:
    """Stream build log lines; raises DockerOpsError with the tail on failure."""
    log_tail: list[str] = []
    try:
        _, logs = client.images.build(
            path=str(context),
            dockerfile=dockerfile,
            tag=tag,
            rm=True,
            forcerm=True,
            timeout=settings.build_timeout_seconds,
        )
        for chunk in logs:
            line = chunk.get("stream") or chunk.get("status") or ""
            if line.strip():
                log_tail.append(line.rstrip())
                yield line.rstrip()
    except BuildError as exc:
        for chunk in exc.build_log:
            line = (chunk.get("stream") or chunk.get("error") or "").rstrip()
            if line:
                log_tail.append(line)
        tail = "\n".join(log_tail[-30:])
        raise DockerOpsError(
            "Image build failed. Last build output:\n\n"
            f"{tail}\n\n"
            "Most build failures come from broken requirements.txt entries — "
            "fix, push, then run: serverchi redeploy <app-name>"
        ) from exc
    except APIError as exc:
        raise DockerOpsError(f"Docker API error during build: {exc.explanation}") from exc


def app_network_name(app_name: str) -> str:
    return f"serverchi-app-{app_name}"


def traefik_labels(app_name: str) -> dict[str, str]:
    host = f"{app_name}.{settings.base_domain}"
    router = f"serverchi-{app_name}"
    return {
        "serverchi.app": app_name,
        "traefik.enable": "true",
        f"traefik.http.routers.{router}.rule": f"Host(`{host}`)",
        f"traefik.http.services.{router}.loadbalancer.server.port": str(settings.container_port),
        "traefik.docker.network": app_network_name(app_name),
    }


def run_container(
    client: docker.DockerClient,
    app_name: str,
    image_tag: str,
    env: dict[str, str],
) -> str:
    """Start (or replace) the app container. Returns the new container id."""
    container_name = f"serverchi-{app_name}"
    network = app_network_name(app_name)
    ensure_network(client, network)

    remove_container(client, container_name)

    try:
        container = client.containers.run(
            image_tag,
            name=container_name,
            detach=True,
            environment=env,
            labels=traefik_labels(app_name),
            network=network,
            restart_policy={"Name": "unless-stopped"},
            mem_limit=settings.app_memory_limit,
            nano_cpus=int(settings.app_cpu_quota * 1e9),
            pids_limit=settings.app_pids_limit,
            security_opt=["no-new-privileges:true"],
        )
    except APIError as exc:
        raise DockerOpsError(f"Could not start container: {exc.explanation}") from exc

    # Traefik must also be attached to this app's network to route to it.
    _attach_traefik(client, network)
    # Same for the managed Postgres, if this app's DATABASE_URL points at it.
    if f"@{settings.managed_pg_app_host}:" in env.get("DATABASE_URL", ""):
        _attach_by_name(client, network, settings.managed_pg_app_host)
    return container.id


def _attach_traefik(client: docker.DockerClient, network_name: str) -> None:
    traefik = _find_traefik(client)
    if traefik is None:
        return  # local dev without Traefik — containers still run, no routing
    network = client.networks.get(network_name)
    if traefik.id not in {c.id for c in network.containers}:
        network.connect(traefik)


def _attach_by_name(client: docker.DockerClient, network_name: str, container_name: str) -> None:
    try:
        target = client.containers.get(container_name)
    except NotFound:
        return
    network = client.networks.get(network_name)
    if target.id not in {c.id for c in network.containers}:
        network.connect(target)


def _find_traefik(client: docker.DockerClient):
    for container in client.containers.list():
        image_tags = container.image.tags or []
        if container.name == "serverchi-traefik" or any("traefik" in t for t in image_tags):
            return container
    return None


def remove_container(client: docker.DockerClient, container_name: str) -> None:
    try:
        old = client.containers.get(container_name)
        old.remove(force=True)
    except NotFound:
        pass


def stop_container(client: docker.DockerClient, container_id: str) -> None:
    try:
        client.containers.get(container_id).stop(timeout=10)
    except NotFound:
        pass


def restart_container(client: docker.DockerClient, container_id: str) -> None:
    try:
        client.containers.get(container_id).restart(timeout=10)
    except NotFound as exc:
        raise DockerOpsError("Container no longer exists — run serverchi redeploy.") from exc


def container_logs(client: docker.DockerClient, container_id: str, tail: int = 200) -> str:
    try:
        return client.containers.get(container_id).logs(tail=tail).decode(errors="replace")
    except NotFound:
        return "(container no longer exists)"


def container_state(client: docker.DockerClient, container_id: str) -> str:
    try:
        return client.containers.get(container_id).status  # running / exited / ...
    except NotFound:
        return "gone"


def destroy_app_resources(client: docker.DockerClient, app_name: str, image_tag: str | None) -> None:
    remove_container(client, f"serverchi-{app_name}")
    try:
        network = client.networks.get(app_network_name(app_name))
        for container in network.containers:
            network.disconnect(container, force=True)
        network.remove()
    except NotFound:
        pass
    if image_tag:
        try:
            client.images.remove(image_tag, force=True)
        except (ImageNotFound, APIError):
            pass
