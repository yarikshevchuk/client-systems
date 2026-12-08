#!/bin/bash
set -e

apt-get update
apt-get install -y nginx certbot cron curl
mkdir -p /var/www/certbot

# Proxy to the app VM, shared by the HTTP and HTTPS configs
cat > /etc/nginx/snippets/app-proxy.conf <<'CONF'
client_max_body_size 100m;

location / {
    proxy_pass http://${app_ip};
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 1h;
}
CONF

# HTTP until the certificate exists, then HTTPS with a redirect from HTTP
cat > /usr/local/bin/https-setup <<'SCRIPT'
#!/bin/bash
set -e
CERT=/etc/letsencrypt/live/${domain}/fullchain.pem

if [ ! -f $CERT ]; then
  cat > /etc/nginx/sites-available/default <<'CONF'
server {
    listen 80 default_server;
    server_name ${domain} www.${domain};
    location /.well-known/acme-challenge/ { root /var/www/certbot; }
    include snippets/app-proxy.conf;
}
CONF
  systemctl reload-or-restart nginx

  # Let's Encrypt can verify the domain only once DNS points here
  MY_IP=$(curl -s -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip)
  for HOST in ${domain} www.${domain}; do
    if [ "$(getent ahostsv4 $HOST | awk 'NR==1 {print $1}')" != "$MY_IP" ]; then
      echo "$(date) $HOST does not resolve to $MY_IP yet"
      exit 0
    fi
  done
  certbot certonly --webroot -w /var/www/certbot -d ${domain} -d www.${domain} \
    -m ${email} --agree-tos --non-interactive --deploy-hook "systemctl reload nginx"
fi

cat > /etc/nginx/sites-available/default <<'CONF'
server {
    listen 80 default_server;
    server_name ${domain} www.${domain};
    location /.well-known/acme-challenge/ { root /var/www/certbot; }
    location / { return 301 https://${domain}$request_uri; }
}

server {
    listen 443 ssl http2 default_server;
    server_name ${domain} www.${domain};
    ssl_certificate /etc/letsencrypt/live/${domain}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/${domain}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header Strict-Transport-Security "max-age=31536000" always;
    include snippets/app-proxy.conf;
}
CONF
systemctl reload-or-restart nginx
SCRIPT
chmod 755 /usr/local/bin/https-setup

# Retry until the certificate is issued; certbot's own timer renews it later
echo "*/5 * * * * root [ -f /etc/letsencrypt/live/${domain}/fullchain.pem ] || /usr/local/bin/https-setup >> /var/log/https-setup.log 2>&1" > /etc/cron.d/https-setup

systemctl enable nginx
/usr/local/bin/https-setup
