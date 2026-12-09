# GCP infrastructure

Terraform for running the app (Postgres + FastAPI + React) on GCP, with a self-hosted GitLab that builds and deploys it.

```
                    ┌──────────── public subnet 10.0.1.0/24 ─────────────┐
Internet ─:80/443─► │ LB VM (e2-micro) – nginx, HTTPS (Let's Encrypt)    │
                    └────────────────────────┬───────────────────────────┘
                                             │ :80
                    ┌──────────── private subnet 10.0.2.0/24 ────────────┐
                    │ App VM (e2-medium)                                 │
                    │   app container  – nginx + FastAPI (image from     │
                    │                    Docker Hub)                     │
                    │   db container   – Postgres, data in /srv/postgres │
                    │        ▲ ssh deploy@app "sudo deploy-app <tag>"    │
                    │ GitLab VM (e2-standard-2)                          │
                    │   GitLab CE + runner (shell executor)              │
                    └────────────────────────────────────────────────────┘
Private VMs ──► Cloud NAT ──► Internet (apt, GitHub, Docker Hub)
App VM ──► Cloud Storage bucket (daily backups)
Team ──► IAP SSH tunnel ──► GitLab VM
Domain ──► Cloud DNS zone ──► A records ──► LB static IP
```

## How a change reaches production

1. Code is pushed to `main` on GitHub.
2. On the GitLab VM, `sync-github` (cron, every 2 min) fetches GitHub `main` and pushes it to the GitLab project. Pull mirroring is a paid GitLab feature, so this script replaces it.
3. The push starts the pipeline from [`.gitlab-ci.yml`](../.gitlab-ci.yml):
   - **build**: `docker build` with the root [`Dockerfile`](../Dockerfile), push `<user>/vns:<commit>` and `:latest` to Docker Hub.
   - **deploy** (manual: press "Deploy" on the pipeline in GitLab): SSH to the app VM as `deploy` and run `sudo /usr/local/bin/deploy-app <commit>`.
4. `deploy-app` pulls that image tag and restarts the app container.

Since 2026-12-09 the deploy job is manual (`when: manual`): a push to `main` builds and pushes the image, and DevOps starts the deploy from the pipeline page when ready.

## Layout

| Path | What it creates |
|---|---|
| `main.tf` | Root module, plus the deploy SSH key pair |
| `modules/network` | VPC, public and private subnets, Cloud Router + NAT for the private subnet |
| `modules/firewall` | Firewall rules (below) |
| `modules/load_balancer` | Public VM with a static IP, nginx proxying to the app VM, HTTPS |
| `modules/dns` | Cloud DNS zone for the domain, A records for `@` and `www` |
| `modules/app_server` | Private app VM, its service account, bucket write access |
| `modules/gitlab` | Private GitLab VM, team IAP/OS Login access |
| `modules/backups` | Cloud Storage bucket for backups |

Repo root: `Dockerfile` (one image: built frontend served by nginx, FastAPI behind it on `/api` and `/ws`), `deploy/nginx.conf`, `.gitlab-ci.yml`.

## Instances

| | LB | App | GitLab |
|---|---|---|---|
| Subnet | public (external IP) | private | private |
| Type | e2-micro (Always Free) | e2-medium | e2-standard-2 (GitLab needs 8 GB RAM) |
| Root disk | 12 GB `pd-standard` | 30 GB (DB and uploads live here) | 40 GB |
| Service account | – | `vns-app` (backup bucket only) | – |
| Private IP | ephemeral | static `10.0.2.2` | ephemeral |
| Public IP | static (`vns-lb-ip`), survives stops and replacements | – | – |

All VMs use Debian 12 and run in `us-central1-a`. The LB (one e2-micro, standard disk under 30 GB) is covered by the Always Free tier. The other VMs are paid from credits.

## Firewall rules

| Rule | Source | Target | Ports |
|---|---|---|---|
| `allow-web` | `0.0.0.0/0` | tag `lb` | tcp 80, 443 |
| `allow-lb-to-app` | tag `lb` | tag `app` | tcp 80 |
| `allow-gitlab-to-app` | tag `gitlab` | tag `app` | tcp 22 (deploys) |
| `allow-ssh-iap` | `35.235.240.0/20` (IAP) | all | tcp 22 |
| `allow-icmp-internal` | both subnets | all | icmp |

## Startup scripts

**LB** (every boot): installs nginx and certbot, proxies everything (including WebSockets) to the app VM. `/usr/local/bin/https-setup`:
- serves HTTP on the domain until a certificate exists;
- once `<domain>` and `www.<domain>` resolve to the LB IP, gets a Let's Encrypt certificate (webroot challenge);
- switches nginx to HTTPS, with HTTP → `https://<domain>` redirects.

A cron job retries it every 5 minutes until the certificate is issued. certbot's timer renews it and reloads nginx.

**App** (every boot, safe to re-run):
- Installs Docker and the compose plugin.
- Creates the `deploy` user with the pipeline's public key. Sudo is limited to one command: `deploy ALL=(root) NOPASSWD: /usr/local/bin/deploy-app`.
- Writes `/opt/app/compose.yml` (`db` + `app`), `app.env` with secrets, and `.env` with the current image tag.
- Installs `/usr/local/bin/deploy-app <tag>` (pull + restart) and `/usr/local/bin/backup-db`.
- Starts Postgres, and the app if an image already exists on Docker Hub.

**GitLab** (first boot only, about 15 min). GitLab's service starts only after boot finishes, so the startup script hands the setup to a separate `gitlab-bootstrap` unit and exits. Running it inside the startup script would deadlock.
1. Installs Docker, GitLab CE (`http://localhost:8080`) and GitLab Runner.
2. Creates a root API token (`/root/.gitlab-token`), the `vns` project and its CI/CD variables: `IMAGE`, `DOCKERHUB_USER`, `DOCKERHUB_TOKEN` (masked), `DEPLOY_HOST`, `DEPLOY_SSH_KEY` (file).
3. Registers an instance runner with the shell executor. `gitlab-runner` is in the `docker` group.
4. Installs `/usr/local/bin/sync-github` and its cron job, then runs it once, which starts the first pipeline.

## Backups

`backup-db` runs daily at 03:00 on the app VM. It uploads `db.sql.gz` (pg_dump) and `uploads.tar.gz` to `gs://<project>-vns-backups/<YYYYMMDD-HHMM>/`. Objects older than 30 days are deleted. The bucket is emptied and removed on `terraform destroy`.

Restore:

```bash
gcloud storage cp gs://<bucket>/<stamp>/db.sql.gz . && gunzip -c db.sql.gz | sudo docker compose -f /opt/app/compose.yml exec -T db psql -U vns vns
```

## Usage

Requirements: Terraform ≥ 1.5, `gcloud` logged in (`gcloud auth login` and `gcloud auth application-default login`), Compute Engine API enabled, a Docker Hub account with an access token (Read & Write).

```bash
cp terraform.tfvars.example terraform.tfvars   # fill in the values
./bootstrap-state.sh <project-id>              # once: state bucket + terraform init
terraform apply
```

### Domain and HTTPS

1. Buy a domain anywhere and set `domain` (without `www`) and `letsencrypt_email` in `terraform.tfvars`.
2. `terraform apply`. It creates a Cloud DNS zone with `@` and `www` A records pointing to the LB IP.
3. Copy `terraform output name_servers` (four `ns-cloud-*.googledomains.com` hosts) into the registrar's custom name servers.
4. Wait for DNS to propagate (minutes to a few hours). Check with `dig +short <domain>`. Within 5 minutes after that the LB gets a certificate and the site works on `https://<domain>`.

Progress is in `/var/log/https-setup.log` on the LB. To retry now: `sudo https-setup`.

The certificate is stored on the LB's boot disk, so a replaced LB VM gets a new one automatically. Let's Encrypt allows 5 identical certificates a week, so avoid recreating the LB many times in a row. Cloud DNS costs about $0.20 a month per zone, paid from credits.

### Terraform state

State lives in the bucket `gs://client-systems-vns-alternative-tfstate` (prefix `terraform/state`), configured in `versions.tf`. GCS locks the state during `apply`, so teammates can't run Terraform at the same time. Versioning is on, so older state versions can be recovered.

The bucket is created outside Terraform by `bootstrap-state.sh`, because Terraform needs it before it can run. `terraform destroy` doesn't touch it. The script also moves an existing local `terraform.tfstate` into the bucket (`terraform init -migrate-state`). After that, check with `terraform state list` and delete the local `terraform.tfstate*` files.

Teammates need `roles/storage.objectAdmin` on the bucket to run Terraform.

`.gitlab-ci.yml` and `Dockerfile` must be on GitHub `main`, because that is what GitLab builds.

The first deploy takes about 20 minutes (GitLab install, then the first pipeline). Until then the site returns 502.

### Opening GitLab (team members)

Emails in `team_emails` get IAP tunnel and OS Login access to the GitLab VM only:

```bash
gcloud compute ssh vns-gitlab --zone us-central1-a --tunnel-through-iap -- -N -L 8080:localhost:8080
```

Then open http://localhost:8080 and sign in as `root` with `gitlab_root_password`. Create personal GitLab accounts for teammates from the Admin area.

### Useful commands

| Where | Command |
|---|---|
| any VM | `sudo journalctl -u google-startup-scripts` (startup log) |
| LB | `sudo https-setup` (get the certificate now), `/var/log/https-setup.log`, `sudo certbot certificates` |
| GitLab | `sudo journalctl -u gitlab-bootstrap -f` (GitLab setup log), done when `/root/.bootstrap-done` exists |
| GitLab | `sudo /usr/local/bin/sync-github` (sync now), `/var/log/sync-github.log` |
| App | `sudo docker compose -f /opt/app/compose.yml ps`, `sudo deploy-app latest` |
| App | `sudo backup-db` (backup now) |

## Variables

| Name | Default | Description |
|---|---|---|
| `project_id` | – | GCP project ID |
| `region` / `zone` | `us-central1` / `-a` | Location (Always Free e2-micro needs us-west1, us-central1 or us-east1) |
| `name` | `vns` | Resource prefix, GitLab project and image name |
| `lb_machine_type` / `lb_disk_size` | `e2-micro` / `12` | Load balancer |
| `lb_public_ip` | `null` | Reserve this exact public IP (e.g. the LB's current one). Empty means GCP picks one |
| `domain` | – | Site domain without `www` |
| `letsencrypt_email` | – | Let's Encrypt account email (expiry notices) |
| `app_private_ip` | `10.0.2.2` | App VM's static private IP, so replacing it doesn't force the LB and GitLab VMs to be recreated |
| `app_machine_type` / `app_disk_size` | `e2-medium` / `30` | App VM |
| `gitlab_machine_type` / `gitlab_disk_size` | `e2-standard-2` / `40` | GitLab VM |
| `team_emails` | `[]` | Google accounts allowed into GitLab over IAP |
| `gitlab_root_password` | – | GitLab root password (8+ chars, not a common word, no `'`) |
| `github_repo` | this repo | Public repo synced into GitLab |
| `dockerhub_user` / `dockerhub_token` | – | Docker Hub account the image is pushed to (public repo `<user>/vns`) |
| `backup_retention_days` | `30` | Backup lifetime |
| `db_password` / `app_secret` | – | Postgres password, backend JWT secret |
| `anthropic_api_key` / `gemini_api_key` | `""` | Optional AI keys |

## Security notes

- Secrets (DB password, Docker Hub token, deploy key, GitLab root password) are in the Terraform state and VM metadata in plain text. Keep `terraform.tfstate` and `terraform.tfvars` out of git (both are ignored).
- Anyone who can run CI jobs on GitLab can use Docker on the GitLab VM and deploy to the app VM.
- If the GCP project belongs to an organization and teammates use outside accounts (e.g. Gmail), they also need `roles/compute.osLoginExternalUser` at organization level.
