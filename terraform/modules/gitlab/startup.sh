#!/bin/bash
set -e

# Everything below runs once, on first boot
[ -f /root/.bootstrap-done ] && exit 0

# GitLab's service starts only after boot finishes, and boot waits for this script,
# so the setup runs as a separate unit: journalctl -u gitlab-bootstrap
if [ -z "$DETACHED" ]; then
  curl -sf -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/instance/attributes/startup-script > /root/bootstrap.sh
  chmod 700 /root/bootstrap.sh
  systemd-run --unit=gitlab-bootstrap --setenv=DETACHED=1 /bin/bash /root/bootstrap.sh
  exit 0
fi

URL=http://localhost:8080
API=$URL/api/v4

apt-get update
apt-get install -y ca-certificates curl git jq cron openssh-client

# Docker, used by the runner to build images
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io
systemctl enable --now docker

# GitLab CE; puma moves off 8080, which GitLab's nginx uses
mkdir -p /etc/gitlab
cat > /etc/gitlab/gitlab.rb <<CONF
external_url '$URL'
puma['port'] = 8081
CONF
curl -fsSL https://packages.gitlab.com/install/repositories/gitlab/gitlab-ce/script.deb.sh | bash
GITLAB_ROOT_PASSWORD='${root_password}' apt-get install -y gitlab-ce
until curl -sf $URL/users/sign_in > /dev/null; do sleep 10; done

# API token for root
TOKEN=$(openssl rand -hex 20)
gitlab-rails runner "
token = User.find_by_username('root').personal_access_tokens.new(name: 'bootstrap', scopes: ['api', 'write_repository', 'create_runner'], expires_at: 365.days.from_now)
token.organization = Organizations::Organization.first if token.respond_to?(:organization=)
token.set_token('$TOKEN')
token.save!
"
echo $TOKEN > /root/.gitlab-token
chmod 600 /root/.gitlab-token
AUTH="PRIVATE-TOKEN: $TOKEN"

# Project and CI/CD variables used by .gitlab-ci.yml
PROJECT_ID=$(curl -sf -H "$AUTH" -d "name=${project}" -d "visibility=private" $API/projects | jq -r .id)

add_var() {
  curl -sf -H "$AUTH" --data-urlencode "key=$1" --data-urlencode "value=$2" -d "masked=$3" $API/projects/$PROJECT_ID/variables > /dev/null
}
add_var IMAGE '${image}' false
add_var DOCKERHUB_USER '${dockerhub_user}' false
add_var DOCKERHUB_TOKEN '${dockerhub_token}' true
add_var DEPLOY_HOST '${app_ip}' false

cat > /root/deploy_key <<'KEY'
${deploy_private_key}
KEY
curl -sf -H "$AUTH" -d key=DEPLOY_SSH_KEY -d variable_type=file --data-urlencode "value@/root/deploy_key" $API/projects/$PROJECT_ID/variables > /dev/null
rm /root/deploy_key

# Runner with shell executor
curl -fsSL https://packages.gitlab.com/install/repositories/runner/gitlab-runner/script.deb.sh | bash
apt-get install -y gitlab-runner
usermod -aG docker gitlab-runner
rm -f /home/gitlab-runner/.bash_logout
RUNNER_TOKEN=$(curl -sf -H "$AUTH" -d runner_type=instance_type -d run_untagged=true -d description=shell $API/user/runners | jq -r .token)
gitlab-runner register --non-interactive --url $URL --token $RUNNER_TOKEN --executor shell
systemctl restart gitlab-runner

# Pull GitHub main and push it to GitLab (pull mirroring is a paid feature)
cat > /usr/local/bin/sync-github <<'SCRIPT'
#!/bin/bash
set -e
MIRROR=/var/opt/github-mirror.git
TOKEN=$(cat /root/.gitlab-token)
[ -d $MIRROR ] || git clone --bare ${github_repo} $MIRROR
git -C $MIRROR fetch origin +refs/heads/main:refs/heads/main
git -C $MIRROR push http://root:$TOKEN@localhost:8080/root/${project}.git main
SCRIPT
chmod 700 /usr/local/bin/sync-github
echo "*/2 * * * * root flock -n /run/sync-github.lock /usr/local/bin/sync-github >> /var/log/sync-github.log 2>&1" > /etc/cron.d/sync-github

/usr/local/bin/sync-github
touch /root/.bootstrap-done
