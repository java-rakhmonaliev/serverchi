# Taking serverchi to production

The stack: one EC2 Docker host (Terraform), Traefik with wildcard TLS
(Cloudflare DNS-01), shared Postgres, the control plane container.
GitHub Actions redeploys the control plane on every push to main.

## One-time setup, in order

### 1. Domain + Cloudflare (after buying serverchi.uz at ahost)
1. Create a free Cloudflare account, add the `serverchi.uz` zone.
2. At ahost, replace the nameservers with the two Cloudflare gives you.
3. In Cloudflare, create an API token: **Zone → DNS → Edit** scoped to
   `serverchi.uz`. This is `CF_DNS_API_TOKEN` (lets Traefik pass the DNS-01
   challenge for the `*.serverchi.uz` wildcard certificate).

### 2. Provision the server
```bash
cd infra/terraform
terraform init
terraform apply -var "ssh_public_key=$(cat ~/.ssh/id_ed25519.pub)"
# note the public_ip output
```

### 3. DNS records (Cloudflare dashboard)
| Type | Name | Content | Proxy |
|---|---|---|---|
| A | `serverchi.uz` | `<public_ip>` | DNS only (grey cloud) |
| A | `*` | `<public_ip>` | DNS only (grey cloud) |

Grey-cloud (DNS only) matters: Traefik terminates TLS itself.

### 4. First boot
```bash
ssh ubuntu@<public_ip>
cd /opt/serverchi/infra
cp .env.prod.example .env && nano .env   # fill in the four secrets
docker compose -f docker-compose.prod.yml up -d --build
```

### 5. Wire up GitHub Actions
Repo → Settings → Secrets and variables → Actions:
- `DEPLOY_HOST` — the public_ip
- `DEPLOY_SSH_KEY` — a private key whose public half is on the server
  (use a dedicated deploy key, not your personal one:
  `ssh-keygen -t ed25519 -f deploy_key`, append `deploy_key.pub` to
  `~/.ssh/authorized_keys` on the server)

### 6. Use it
```bash
serverchi login --server https://api.serverchi.uz --token <SERVERCHI_API_TOKEN>
serverchi deploy https://github.com/you/your-django-app
# 🚀 Live at https://your-django-app.serverchi.uz
```

## Day-2 notes
- Dangling images are pruned nightly (`/etc/cron.daily/serverchi-docker-prune`).
- Control-plane state lives in the `serverchi` database on the shared
  Postgres; user app databases live alongside it, one per app.
- To resize: `terraform apply -var instance_type=t3.medium ...`
  (stops and restarts the instance; containers come back via
  `restart: unless-stopped`).
