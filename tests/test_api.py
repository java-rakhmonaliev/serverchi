import pytest
from fastapi.testclient import TestClient

from serverchi import jobs
from serverchi.api.main import app as fastapi_app
from serverchi.db import init_db


@pytest.fixture(autouse=True)
def no_real_deploys(monkeypatch):
    submitted = []
    monkeypatch.setattr(jobs, "submit_deploy", lambda app_id, dep_id: submitted.append((app_id, dep_id)))
    # routes.py imports the jobs module itself, so patching the module attr is enough
    return submitted


@pytest.fixture
def client():
    init_db()
    with TestClient(fastapi_app) as c:
        yield c


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_deploy_creates_app_and_queues_job(client, no_real_deploys):
    response = client.post("/api/apps", json={"repo_url": "https://github.com/x/todo-one"})
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "todo-one"
    assert body["latest_deployment"]["status"] == "queued"
    assert len(no_real_deploys) == 1


def test_deploy_rejects_reserved_name(client):
    response = client.post(
        "/api/apps", json={"repo_url": "https://github.com/x/y", "name": "traefik"}
    )
    assert response.status_code == 422
    assert "reserved" in response.json()["detail"]


def test_name_collision_different_repo_conflicts(client):
    client.post("/api/apps", json={"repo_url": "https://github.com/a/collide"})
    response = client.post("/api/apps", json={"repo_url": "https://github.com/b/collide"})
    assert response.status_code == 409


def test_same_repo_redeploys_instead_of_conflict(client, no_real_deploys):
    client.post("/api/apps", json={"repo_url": "https://github.com/a/again"})
    response = client.post("/api/apps", json={"repo_url": "https://github.com/a/again"})
    assert response.status_code == 201
    assert len(no_real_deploys) == 2


def test_config_roundtrip_masks_secrets(client):
    client.post("/api/apps", json={"repo_url": "https://github.com/x/cfg-app"})
    response = client.put(
        "/api/apps/cfg-app/config",
        json={"env_vars": {"SECRET_KEY": "super-secret-value-123", "DEBUG": "False"}},
    )
    assert response.status_code == 200
    listing = client.get("/api/apps/cfg-app/config").json()
    assert listing["DEBUG"] == "False"
    assert "super-secret-value-123" not in listing["SECRET_KEY"]
    assert client.delete("/api/apps/cfg-app/config/DEBUG").status_code == 204
    assert "DEBUG" not in client.get("/api/apps/cfg-app/config").json()


def test_unknown_app_404(client):
    assert client.get("/api/apps/nope").status_code == 404


def test_api_token_enforced(monkeypatch):
    from serverchi.config import settings

    monkeypatch.setattr(settings, "api_token", "sekret")
    init_db()
    with TestClient(fastapi_app) as c:
        assert c.get("/api/apps").status_code == 401
        assert c.get("/api/apps", headers={"Authorization": "Bearer sekret"}).status_code == 200
        assert c.get("/healthz").status_code == 200  # health stays open
