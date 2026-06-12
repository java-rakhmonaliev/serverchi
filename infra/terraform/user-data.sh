#!/bin/bash
# First-boot setup for the serverchi host: Docker, swap, repo checkout.
set -euxo pipefail

# Docker
curl -fsSL https://get.docker.com | sh
usermod -aG docker ubuntu

# 2G swap — t3.small has 2GB RAM and pip builds are memory-hungry
fallocate -l 2G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

# Repo checkout that GitHub Actions will keep updated
git clone https://github.com/java-rakhmonaliev/serverchi.git /opt/serverchi
chown -R ubuntu:ubuntu /opt/serverchi

# Nightly cleanup of dangling build layers (the classic disk-filler)
cat > /etc/cron.daily/serverchi-docker-prune <<'EOF'
#!/bin/sh
docker image prune -af --filter "until=72h"
docker builder prune -af --filter "until=72h"
EOF
chmod +x /etc/cron.daily/serverchi-docker-prune
