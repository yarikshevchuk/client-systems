#!/bin/bash
set -e

# Docker and gcsfuse
if ! command -v docker; then
  # Match the GCP VPC MTU, otherwise outbound HTTPS from containers can hang
  mkdir -p /etc/docker
  echo '{"mtu": 1460}' > /etc/docker/daemon.json

  apt-get update
  apt-get install -y ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  CODENAME=$(. /etc/os-release && echo $VERSION_CODENAME)
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $CODENAME stable" > /etc/apt/sources.list.d/docker.list
  curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg -o /etc/apt/keyrings/gcsfuse.asc
  echo "deb [signed-by=/etc/apt/keyrings/gcsfuse.asc] https://packages.cloud.google.com/apt gcsfuse-$CODENAME main" > /etc/apt/sources.list.d/gcsfuse.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io gcsfuse
  systemctl enable --now docker
fi

# Uploads live in a bucket shared by all app VMs
mkdir -p /srv/uploads
mountpoint -q /srv/uploads || gcsfuse --implicit-dirs --file-mode 666 --dir-mode 777 -o allow_other ${uploads_bucket} /srv/uploads

mkdir -p /opt/app
cat > /opt/app/app.env <<'CONF'
DATABASE_URL=postgresql://vns:${db_password}@${db_host}:5432/vns
APP_SECRET=${app_secret}
ANTHROPIC_API_KEY=${anthropic_api_key}
GEMINI_API_KEY=${gemini_api_key}
OPENROUTER_API_KEY=${openrouter_api_key}
OPENROUTER_MODEL=${openrouter_model}
CONF
chmod 600 /opt/app/app.env

# Every boot runs the deployed image (:stable); the pipeline deploys by replacing the VMs
echo '${dockerhub_token}' | docker login -u ${dockerhub_user} --password-stdin
# Before the first deploy there is no :stable yet, so start from the newest build
docker pull ${image}:stable || { docker pull ${image}:latest && docker tag ${image}:latest ${image}:stable; }
docker rm -f app || true
docker run -d --name app --restart always -p 80:80 \
  --env-file /opt/app/app.env -v /srv/uploads:/app/uploads ${image}:stable
docker image prune -f
