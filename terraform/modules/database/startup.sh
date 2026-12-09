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

mkdir -p /opt/db /srv/postgres
cd /opt/db

# Every app instance opens its own connections, so allow more than the default 100
cat > compose.yml <<'CONF'
services:
  db:
    image: pgvector/pgvector:0.8.7-pg16-trixie
    restart: always
    command: postgres -c max_connections=300
    environment:
      POSTGRES_USER: vns
      POSTGRES_PASSWORD: ${db_password}
      POSTGRES_DB: vns
    ports:
      - "5432:5432"
    volumes:
      - /srv/postgres:/var/lib/postgresql/data
CONF
chmod 600 compose.yml

cat > /usr/local/bin/backup-db <<'CONF'
#!/bin/bash
set -eo pipefail
STAMP=$(date +%Y%m%d-%H%M)
docker compose -f /opt/db/compose.yml exec -T db pg_dump -U vns vns | gzip > /tmp/db.sql.gz
gcloud storage cp /tmp/db.sql.gz gs://${bucket}/$STAMP/
rm /tmp/db.sql.gz
CONF
chmod 755 /usr/local/bin/backup-db
echo "0 3 * * * root /usr/local/bin/backup-db >> /var/log/backup-db.log 2>&1" > /etc/cron.d/backup-db

docker compose up -d
