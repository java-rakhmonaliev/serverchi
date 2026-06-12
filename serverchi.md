# Serverchi — Project Overview
> `serverchi.uz` — *the one who handles your servers*

---

## What Is It?

A self-hosted mini PaaS (Platform as a Service) — your own Heroku clone.

A user submits a GitHub repository link. Serverchi automatically clones it, detects the project type, builds a Docker container, runs it, and routes a live subdomain to it. No manual server setup, no DevOps knowledge required from the user.

**Beta scope: Django projects only.**

---

## The Problem

Deploying a web app is still unnecessarily hard for most developers. Heroku is expensive. AWS is overwhelming. Railway and Render are decent but not yours. There is no Uzbek-built, Uzbek-owned deployment platform.

**Serverchi is the solution** — simple, fast, one command to go from GitHub repo to live URL.

---

## How It Works

```
User submits GitHub URL
        ↓
Clone repo → validate it's Django
(look for manage.py + requirements.txt)
        ↓
Prompt for environment variables
(.env.example detection or manual input)
        ↓
Handle database
(provision managed DB or accept external URL)
        ↓
Auto-generate Dockerfile
(python base image, pip install, collectstatic, gunicorn)
        ↓
docker build → docker run
(with Traefik labels for subdomain routing)
        ↓
Return: https://theirapp.serverchi.uz
```

---

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Control plane | FastAPI or Django | FastAPI is lighter; Django is ironic/fun |
| Async jobs | Celery + Redis | Deployments take time, can't block HTTP |
| Container engine | Docker SDK (Python) | Programmatic `build()` + `run()` |
| Routing | Traefik | Dynamic config via Docker labels, zero reload |
| Database | PostgreSQL | Track apps, deployments, logs |
| DNS | Wildcard `*.serverchi.uz` | One DNS record covers all subdomains |

---

## Three Core Systems

### 1. Control Plane
Your web app. Accepts GitHub URLs, tracks deployments, manages state. Exposes the API and dashboard.

### 2. Build & Run Engine
Clones the repo → detects Django → generates a `Dockerfile` on the fly → builds the image → runs the container. Powered by the **Docker SDK for Python**.

### 3. Routing Layer
Maps `{app-name}.serverchi.uz` → the correct running container. **Traefik** handles this dynamically via Docker labels. No nginx reload scripts needed.

---

## CLI

The binary is `serverchi`. Full name, no shortcuts. It's the brand.

```bash
# Auth
serverchi login
serverchi logout

# App lifecycle
serverchi deploy <github-url>      # the main event
serverchi apps                     # list all deployed apps
serverchi status <app-name>        # running, building, or crashed
serverchi logs <app-name>          # tail container logs
serverchi open <app-name>          # open subdomain in browser

# Environment variables
serverchi config set <app-name> KEY=VALUE
serverchi config list <app-name>
serverchi config unset <app-name> KEY

# App management
serverchi restart <app-name>
serverchi stop <app-name>
serverchi destroy <app-name>       # tears down container + removes subdomain
serverchi redeploy <app-name>      # pulls latest from same GitHub URL
```

The ideal experience:
```bash
serverchi deploy https://github.com/java-rakhmonaliev/todo
# Cloning repository...        ✓
# Detecting project type...    ✓ Django detected
# Building image...            ████████████ ✓
# Starting container...        ✓
# 🚀 Live at https://todo.serverchi.uz
```

---

## Deployment Scenarios & Error Handling

Every failure must return a **fixable message**, never a silent crash.

### Detection Logic

```
deploy
  ├── clone repo
  ├── find manage.py?           → no  → fail with message
  ├── find requirements.txt?    → no  → fail with message
  ├── django in requirements?   → no  → warn
  ├── find .env.example?        → yes → prompt for vars
  │                             → no  → auto-gen SECRET_KEY, ask for extras
  ├── database needed?          → provision or accept external URL
  ├── build image
  ├── run container
  └── return subdomain
```

### Scenario 1 — Happy Path
```
Cloning repository...        ✓
Detecting project type...    ✓ Django detected
Checking requirements.txt... ✓ Found
Checking for .env.example... ✓ Found — 3 variables detected

  SECRET_KEY: **********************
  DATABASE_URL: (press enter for serverchi managed DB)
  DEBUG: False

Building image...            ████████████ ✓
🚀 Live at https://todo.serverchi.uz
```

### Scenario 2 — No `.env` / No `.env.example`
```
Checking for .env.example... ✗ Not found

  ⚠ No environment variables detected.
  Django requires at least SECRET_KEY to run.

  Add variables now? [Y/n]: Y
  SECRET_KEY: (auto-generated) ✓

Continuing with 1 variable set...
```
Serverchi auto-generates `SECRET_KEY` at minimum. Does not block the deploy.

### Scenario 3 — No `requirements.txt`
```
Checking requirements.txt... ✗ Not found

  ✗ Deploy failed.
  serverchi needs a requirements.txt to install dependencies.

    pip freeze > requirements.txt
    git add requirements.txt && git commit -m "add requirements"
    git push

  Then run: serverchi redeploy todo
```
Hard stop. Cannot guess dependencies.

### Scenario 4 — No `manage.py`
```
Detecting project type... ✗ Not a Django project

  serverchi beta only supports Django projects.
  Expected to find manage.py in the repo root.

  Is your project in a subdirectory? Try:
    serverchi deploy https://github.com/you/repo --dir=myapp
```

### Scenario 5 — `manage.py` found but Django not in `requirements.txt`
```
Validating dependencies... ✗ Django not found in requirements.txt

  serverchi detected manage.py but Django is missing
  from your requirements.txt. It may be incomplete.

  Run: pip freeze > requirements.txt
```

---

## Database Handling

### The Problem
- AWS RDS per app = too expensive for beta
- Ignoring databases = most Django apps are broken without one

### Beta Solution — One Postgres, Many Databases

```
Your Server
├── serverchi core
├── traefik
├── app containers...
└── one Postgres instance
      ├── todo_db
      ├── blogapp_db
      └── portfolio_db
```

When an app is deployed, serverchi runs:
```sql
CREATE DATABASE todo_db;
CREATE USER todo_user WITH PASSWORD 'xyz';
GRANT ALL ON DATABASE todo_db TO todo_user;
```
Then auto-injects `DATABASE_URL` into the container.

### What the User Sees
```
Database options:

[1] Serverchi managed DB (free during beta)
    → isolated DB on shared Postgres instance
    → DATABASE_URL auto-injected

[2] Bring your own
    → paste any external DATABASE_URL
    → Supabase, Neon, Railway, anything
```

### Growth Tiers

| Stage | Approach | Cost |
|---|---|---|
| Beta | Shared Postgres on same server | ~$0 |
| Early product | Dedicated Postgres VPS per tier | ~$5-20/mo |
| Scale | Neon.tech API or AWS RDS per app | Pay as you go |

> **Neon.tech** is worth integrating later — they have a free tier and a proper API for programmatically creating Postgres databases per deployment.

---

## Suggested Build Order

| Week | Goal |
|---|---|
| 1 | Clone a repo, detect Django, generate + build Dockerfile programmatically, run locally |
| 2 | Integrate Traefik, get subdomain routing working locally with `*.localhost` |
| 3 | Build the control plane API — submit URL → Celery job → deploy |
| 4 | Simple frontend dashboard, deploy logs, env var support |

---

## The Big Challenges

- **Environment variables** — need a clean way to collect before deploy
- **Databases** — provisioning isolated DBs without waste
- **Port management** — let Traefik handle via Docker networking (not manual ports)
- **Build failures** — broken `requirements.txt` should fail with readable logs, not silently die
- **Subdomains** — need wildcard DNS `*.serverchi.uz` pointing to your server
