#!/bin/bash
set -e

# Docker and compose plugin
if ! command -v docker; then
  apt-get update
  apt-get install -y ca-certificates curl cron
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable --now docker
fi

# Pipeline logs in as "deploy" and may run only deploy-app as root
id deploy || useradd -m -s /bin/bash deploy
mkdir -p /home/deploy/.ssh
echo "${deploy_public_key}" > /home/deploy/.ssh/authorized_keys
chown -R deploy:deploy /home/deploy/.ssh
chmod 700 /home/deploy/.ssh
chmod 600 /home/deploy/.ssh/authorized_keys
echo "deploy ALL=(root) NOPASSWD: /usr/local/bin/deploy-app" > /etc/sudoers.d/deploy
chmod 440 /etc/sudoers.d/deploy

mkdir -p /opt/app /srv/postgres /srv/uploads
cd /opt/app

cat > compose.yml <<'CONF'
services:
  db:
    image: postgres:16
    restart: always
    environment:
      POSTGRES_USER: vns
      POSTGRES_PASSWORD: ${db_password}
      POSTGRES_DB: vns
    volumes:
      - /srv/postgres:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U vns -d vns"]
      interval: 3s
      retries: 20

  app:
    image: ${image}:$${TAG}
    restart: always
    env_file: app.env
    ports:
      - "80:80"
    volumes:
      - /srv/uploads:/app/uploads
    depends_on:
      db:
        condition: service_healthy

# Match the GCP VPC MTU, otherwise outbound HTTPS from containers can hang
networks:
  default:
    driver_opts:
      com.docker.network.driver.mtu: "1460"
CONF

cat > app.env <<'CONF'
DATABASE_URL=postgresql://vns:${db_password}@db:5432/vns
APP_SECRET=${app_secret}
ANTHROPIC_API_KEY=${anthropic_api_key}
GEMINI_API_KEY=${gemini_api_key}
OPENROUTER_API_KEY=${openrouter_api_key}
OPENROUTER_MODEL=${openrouter_model}
CONF
chmod 600 compose.yml app.env

[ -f .env ] || echo "TAG=latest" > .env

cat > /usr/local/bin/deploy-app <<'CONF'
#!/bin/bash
set -e
TAG=$1
if [[ ! $TAG =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "Usage: deploy-app <image tag>"
  exit 1
fi
cd /opt/app
echo "TAG=$TAG" > .env
docker compose pull app
docker compose up -d
docker image prune -f
CONF

cat > /usr/local/bin/backup-db <<'CONF'
#!/bin/bash
set -eo pipefail
STAMP=$(date +%Y%m%d-%H%M)
cd /opt/app
docker compose exec -T db pg_dump -U vns vns | gzip > /tmp/db.sql.gz
tar czf /tmp/uploads.tar.gz -C /srv uploads
gcloud storage cp /tmp/db.sql.gz /tmp/uploads.tar.gz gs://${bucket}/$STAMP/
rm /tmp/db.sql.gz /tmp/uploads.tar.gz
CONF
chmod 755 /usr/local/bin/deploy-app /usr/local/bin/backup-db

echo "0 3 * * * root /usr/local/bin/backup-db >> /var/log/backup-db.log 2>&1" > /etc/cron.d/backup-db

# Start the DB; the app starts once an image exists on Docker Hub
docker compose up -d db
/usr/local/bin/deploy-app "$(cut -d= -f2 .env)" || echo "No image yet, waiting for the pipeline"
