# serverchi

> `serverchi.uz` — *the one who handles your servers*

A self-hosted mini PaaS: submit a GitHub URL, get a live subdomain. Beta scope is **Django projects only**.

```bash
serverchi deploy https://github.com/you/todo
# Cloning repository...        ✓
# Detecting project type...    ✓ Django detected
# Building image...            ✓
# 🚀 Live at https://todo.serverchi.uz
```

## Architecture

- **Control plane** — FastAPI app (`serverchi.api`) that tracks apps and deployments in SQLite/Postgres and runs deploy jobs in background workers.
- **Build & run engine** (`serverchi.engine`) — clones the repo, validates it's Django, generates a Dockerfile, builds and runs the container via the Docker SDK with hard resource limits.
- **Routing** — Traefik discovers app containers through Docker labels; each app gets `{name}.{SERVERCHI_BASE_DOMAIN}` on its own Docker network.

## Quickstart (local dev)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 1. Start Traefik (routes *.localhost to app containers)
docker compose -f infra/docker-compose.yml up -d

# 2. Start the control plane
uvicorn serverchi.api.main:app --port 8585

# 3. Deploy something
serverchi deploy https://github.com/you/your-django-app
serverchi apps
serverchi logs your-django-app
```

Apps are reachable at `http://{name}.localhost` (Traefik listens on :80).

## Configuration

All settings are env vars prefixed `SERVERCHI_` (or a `.env` file):

| Variable | Default | Purpose |
|---|---|---|
| `SERVERCHI_BASE_DOMAIN` | `localhost` | Apps live at `{name}.{base_domain}` |
| `SERVERCHI_DATABASE_URL` | `sqlite:///serverchi.db` | Control-plane DB |
| `SERVERCHI_API_TOKEN` | unset | If set, API requires `Authorization: Bearer` |
| `SERVERCHI_MANAGED_PG_ADMIN_DSN` | unset | Admin DSN for provisioning per-app databases |
| `SERVERCHI_APP_MEMORY_LIMIT` | `512m` | Per-container memory cap |
| `SERVERCHI_BUILD_TIMEOUT_SECONDS` | `600` | Docker build timeout |

## Notes for deployed apps

- `SECRET_KEY` is auto-generated on first deploy and persisted — redeploys keep it.
- `migrate` runs automatically on container start; `collectstatic` runs at build time (best-effort).
- `ALLOWED_HOSTS`, `DJANGO_ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` env vars are injected — read them in `settings.py` for zero-config hosting:
  ```python
  ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost").split(",")
  ```
- User containers run with memory/CPU/pid limits, `no-new-privileges`, and an isolated network shared only with Traefik.

## Tests

```bash
pytest
```

Engine and API tests run without Docker; nothing touches the network.
