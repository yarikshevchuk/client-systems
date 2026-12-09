# GCP infrastructure

Terraform for running the app (Postgres + FastAPI + React) on GCP behind an autoscaled instance group, with a self-hosted GitLab that builds and deploys it.

```
Domain ──► Cloud DNS ──► A records ──► LB IP
                                         │
Internet ─:443 (:80 → redirect)─► Google HTTPS load balancer (managed certificate)
                                         │ :80, health check /api/health
                    ┌──────────── private subnet 10.0.2.0/24 ────────────────┐
                    │ App instance group (e2-medium × 1–3, autoscaled)       │
                    │   app container – nginx + FastAPI (image: Docker Hub)  │
                    │   /srv/uploads  – uploads bucket mounted with gcsfuse  │
                    │        │ :5432                                         │
                    │ DB VM (e2-medium, static 10.0.2.3)                     │
                    │   Postgres container, data in /srv/postgres            │
                    │ GitLab VM (e2-standard-2)                              │
                    │   GitLab CE + runner; deploys with gcloud              │
                    └────────────────────────────────────────────────────────┘
Private VMs ──► Cloud NAT ──► Internet (apt, GitHub, Docker Hub)
DB VM ──► backups bucket (daily pg_dump)
Team ──► IAP SSH tunnel ──► GitLab VM
```

## Autoscaling

The app VMs are identical and keep nothing of their own, so any of them can be added or removed at any time:

| Shared state | Where it lives |
|---|---|
| Database | DB VM (`vns-db`), reached at `10.0.2.3:5432` |
| Uploaded files | Cloud Storage bucket `<project>-vns-uploads`, mounted at `/srv/uploads` on every app VM with gcsfuse |
| Live events (WebSocket) | Postgres `NOTIFY`: the instance that handles a request writes the event to `live_events` and notifies; every instance listens and sends it to its own connected users |
| Login | JWT tokens, checked by any instance |

How the group behaves:

- **Instance template** (`vns-app-*`): Debian 12, e2-medium (4 GB RAM: the RAG embedding model needs about 1 GB), startup script that installs Docker and gcsfuse, mounts the uploads bucket and runs `<user>/vns:stable`.
- **Instance group** (`vns-app`, zone `us-central1-a`): creates the VMs from the template.
- **Autoscaler**: keeps average CPU near 60% with 1–3 VMs (`app_min_size`, `app_max_size`, `app_cpu_target`). A new VM needs about 3–4 minutes to install and start, so the autoscaler waits 240 s before judging it.
- **Scaling schedules** for known peaks such as exam sessions (`scaling_schedules`). During a schedule the group keeps at least `min_size` VMs, so capacity is ready before the traffic arrives. CPU-based scaling still adds more on top. Example:

  ```hcl
  # cron: minute hour day-of-month month day-of-week, in time_zone (Europe/Kyiv)
  scaling_schedules = {
    winter-exams = { schedule = "0 8 * 1 1-6", duration_hours = 12, min_size = 3 } # January, Mon–Sat 08:00–20:00
    summer-exams = { schedule = "0 8 * 6 1-6", duration_hours = 12, min_size = 3 } # June
  }
  ```

- **Autohealing**: the health check calls `/api/health` (app + DB query) every 10 s. A VM that fails 3 checks in a row is recreated, after a 5-minute grace period for new VMs.
- **Load balancer**: Google's global external Application Load Balancer. It sends traffic only to healthy VMs, spreading it by their load. The backend timeout is 1 hour, so WebSockets stay open. The browser reconnects within 2 s if its VM goes away.

Free trial accounts have a fixed vCPU quota that can't be raised. Check **IAM & Admin → Quotas** (Compute Engine API, CPUs in `us-central1`) before raising `app_max_size`. e2-medium VMs have 2 vCPUs each, and a deploy briefly needs one extra app VM.

## How a change reaches production

1. Code is pushed to `main` on GitHub.
2. On the GitLab VM, `sync-github` (cron, every 2 min) fetches GitHub `main` and pushes it to the GitLab project. Pull mirroring is a paid GitLab feature, so this script replaces it.
3. The push starts the pipeline from [`.gitlab-ci.yml`](../.gitlab-ci.yml):
   - **build**: `docker build` with the root [`Dockerfile`](../Dockerfile), push `<user>/vns:<commit>` and `:latest` to Docker Hub.
   - **deploy** (manual: press "Deploy" on the pipeline in GitLab): tags the commit's image as `:stable`, then runs `gcloud compute instance-groups managed rolling-action replace vns-app`. The group creates one new VM (which pulls `:stable`), waits until it is healthy, then deletes an old one, and repeats. Capacity never drops. The job waits until the group is stable.

App VMs always run `:stable`, so VMs the autoscaler adds between a build and its deploy still run the deployed version, not the newly built one.

The GitLab VM runs as the `vns-gitlab` service account, which may manage Compute Engine instances and act as the app VMs' service account. That is all the pipeline needs; there are no SSH keys.

The database VM runs Postgres from `pgvector/pgvector:0.8.7-pg16-trixie` (PostgreSQL 16 with the pgvector extension for RAG search, `modules/database/startup.sh`). It is built on the same Debian 13 / glibc 2.41 as `postgres:16`, so existing data and text indexes stay valid; if Postgres logs a "collation version mismatch" warning after the switch, run `REINDEX DATABASE vns;` and `ALTER DATABASE vns REFRESH COLLATION VERSION;`. The backend creates the extension and the HNSW index itself on start; without the extension RAG search falls back to Python.

## Layout

| Path | What it creates |
|---|---|
| `modules/network` | VPC, public and private subnets, Cloud Router + NAT for the private subnet |
| `modules/firewall` | Firewall rules (below) |
| `modules/load_balancer` | Global IP, managed certificate, backend service, HTTPS proxy, HTTP → HTTPS redirect |
| `modules/dns` | Cloud DNS zone for the domain, A records for `@` and `www` |
| `modules/app` | Instance template, instance group, autoscaler, health check, uploads bucket, `vns-app` service account |
| `modules/database` | DB VM with a static private IP, `vns-db` service account |
| `modules/gitlab` | GitLab VM, its deployer service account, team IAP/OS Login access |
| `modules/backups` | Cloud Storage bucket for DB backups |

Repo root: `Dockerfile` (one image: built frontend served by nginx, FastAPI behind it on `/api` and `/ws`), `deploy/nginx.conf`, `.gitlab-ci.yml`.

The public subnet is empty now (the load balancer is a Google service, not a VM). It is kept for future public VMs.

## Instances

| | App (group) | DB | GitLab |
|---|---|---|---|
| Count | 1–3, autoscaled | 1 | 1 |
| Type | e2-medium | e2-medium | e2-standard-2 (GitLab needs 8 GB RAM) |
| Root disk | 15 GB | 30 GB (DB data lives here) | 40 GB |
| Service account | `vns-app` (uploads bucket) | `vns-db` (backups bucket) | `vns-gitlab` (deploys) |
| Private IP | ephemeral | static `10.0.2.3` | ephemeral |

All VMs use Debian 12, run in `us-central1-a` in the private subnet, and have no public IP.

## Firewall rules

| Rule | Source | Target | Ports |
|---|---|---|---|
| `allow-lb-to-app` | `130.211.0.0/22`, `35.191.0.0/16` (Google LB and health checks) | tag `app` | tcp 80 |
| `allow-app-to-db` | tag `app` | tag `db` | tcp 5432 |
| `allow-ssh-iap` | `35.235.240.0/20` (IAP) | all | tcp 22 |
| `allow-icmp-internal` | both subnets | all | icmp |

## Startup scripts

**App** (every boot, so every new VM):
- Installs Docker (bridge MTU 1460 to match the VPC) and gcsfuse.
- Mounts the uploads bucket at `/srv/uploads`.
- Writes `/opt/app/app.env` (DB address, secrets), logs in to Docker Hub (authenticated pulls have higher rate limits), pulls `:stable` and runs it as the `app` container on port 80. Before the first deploy there is no `:stable` yet, so it falls back to `:latest`.

The backend creates its tables on start. When several VMs start at once, a Postgres advisory lock lets only one of them create the schema and seed demo data. Each VM then warms up RAG search; another advisory lock (per course) makes sure only one VM at a time indexes a course's materials.

**DB** (every boot, safe to re-run): installs Docker, runs `pgvector/pgvector:0.8.7-pg16-trixie` (Postgres 16 + pgvector) with `max_connections=300` (every app VM opens its own connections), and installs `/usr/local/bin/backup-db` with a daily cron job.

Terraform ignores later edits to the DB script: applying one would recreate the VM and delete the database with it. To change the script, see [Changing the DB VM script](#changing-the-db-vm-script).

**GitLab** (first boot only, about 15 min). GitLab's service starts only after boot finishes, so the startup script hands the setup to a separate `gitlab-bootstrap` unit and exits. Running it inside the startup script would deadlock.
1. Installs Docker, GitLab CE (`http://localhost:8080`) and GitLab Runner.
2. Creates a root API token (`/root/.gitlab-token`), the `vns` project and its CI/CD variables: `IMAGE`, `DOCKERHUB_USER`, `DOCKERHUB_TOKEN` (masked).
3. Registers an instance runner with the shell executor. `gitlab-runner` is in the `docker` group.
4. Installs `/usr/local/bin/sync-github` and its cron job, then runs it once, which starts the first pipeline.

Terraform ignores later edits to this script, so changing it never reinstalls GitLab.

## Backups

`backup-db` runs daily at 03:00 on the DB VM and uploads `db.sql.gz` (pg_dump) to `gs://<project>-vns-backups/<YYYYMMDD-HHMM>/`. Objects older than 30 days are deleted. Uploaded files are already in Cloud Storage, so they aren't copied again. Both buckets are emptied and removed on `terraform destroy`.

Restore (on the DB VM):

```bash
gcloud storage cp gs://<project>-vns-backups/<stamp>/db.sql.gz .
sudo docker compose -f /opt/db/compose.yml exec -T db psql -U vns -d postgres -c "drop database vns with (force)" -c "create database vns"
gunzip -c db.sql.gz | sudo docker compose -f /opt/db/compose.yml exec -T db psql -U vns vns
```

Then replace the app VMs (command in [Useful commands](#useful-commands)), so they reconnect and create any tables the dump doesn't have.

## Usage

Requirements: Terraform ≥ 1.5, `gcloud` logged in (`gcloud auth login` and `gcloud auth application-default login`), Compute Engine API enabled, a Docker Hub account with an access token (Read & Write).

```bash
cp terraform.tfvars.example terraform.tfvars   # fill in the values
./bootstrap-state.sh <project-id>              # once: state bucket + terraform init
terraform apply
```

`.gitlab-ci.yml` and `Dockerfile` must be on GitHub `main`, because that is what GitLab builds. The first deploy takes about 20 minutes (GitLab install, then the first pipeline). Until an image exists, app VMs fail their health checks and the site returns 502.

### Domain and HTTPS

1. Buy a domain anywhere and set `domain` (without `www`) in `terraform.tfvars`.
2. `terraform apply`. It creates a Cloud DNS zone with `@` and `www` A records pointing to the load balancer IP, and a Google-managed certificate for both names.
3. Copy `terraform output name_servers` (four `ns-cloud-*.googledomains.com` hosts) into the registrar's custom name servers.
4. Once DNS points to the LB, Google issues the certificate, usually within 15–60 minutes. Until then HTTPS fails with an SSL error. Check the status:

   ```bash
   gcloud compute ssl-certificates describe vns-cert --global --format="value(managed.status, managed.domainStatus)"
   ```

Google renews the certificate automatically.

### Moving from the single app VM

For a project created before the instance group existed. `terraform apply` deletes the old `vns-app` VM with its disk, so back it up first.

1. Back up the DB and uploads on the old VM:

   ```bash
   gcloud compute ssh vns-app --zone us-central1-a --tunnel-through-iap -- sudo backup-db
   ```

2. Remove `lb_public_ip` and `letsencrypt_email` from `terraform.tfvars`, then run `terraform apply`. It:
   - deletes `vns-lb` and `vns-app`;
   - creates the DB VM, the instance group and the load balancer (new IP; Cloud DNS records follow it);
   - stops and starts the GitLab VM once, to attach its service account.

3. Restore the DB on `vns-db` as in [Backups](#backups), using the stamp from step 1.
4. Copy the uploads into the new bucket (from any machine with `gcloud`):

   ```bash
   gcloud storage cp gs://<project>-vns-backups/<stamp>/uploads.tar.gz . && tar xzf uploads.tar.gz
   gcloud storage rsync -r uploads gs://<project>-vns-uploads
   ```

5. Wait for the new certificate (see [Domain and HTTPS](#domain-and-https)).
6. Optional: delete the unused `DEPLOY_HOST` and `DEPLOY_SSH_KEY` variables in GitLab (project → Settings → CI/CD → Variables).

### Changing the DB VM script

After editing `modules/database/startup.sh`, push it to the running VM and run it. The VM and its data stay; only the Postgres container restarts, which takes a few seconds:

```bash
sudo backup-db                                    # on vns-db first, just in case
terraform apply -refresh-only                     # stores the new script in the db_startup_script output
terraform output -raw db_startup_script > /tmp/db-startup.sh
gcloud compute instances add-metadata vns-db --zone us-central1-a --metadata-from-file startup-script=/tmp/db-startup.sh
rm /tmp/db-startup.sh
gcloud compute ssh vns-db --zone us-central1-a --tunnel-through-iap -- sudo google_metadata_script_runner startup
```

### Terraform state

State lives in the bucket `gs://client-systems-vns-alternative-tfstate` (prefix `terraform/state`), configured in `versions.tf`. GCS locks the state during `apply`, so teammates can't run Terraform at the same time. Versioning is on, so older state versions can be recovered.

The bucket is created outside Terraform by `bootstrap-state.sh`, because Terraform needs it before it can run. `terraform destroy` doesn't touch it. The script also moves an existing local `terraform.tfstate` into the bucket (`terraform init -migrate-state`). After that, check with `terraform state list` and delete the local `terraform.tfstate*` files.

Teammates need `roles/storage.objectAdmin` on the bucket to run Terraform.

### Opening GitLab (team members)

Emails in `team_emails` get IAP tunnel and OS Login access to the GitLab VM only:

```bash
gcloud compute ssh vns-gitlab --zone us-central1-a --tunnel-through-iap -- -N -L 8080:localhost:8080
```

Then open http://localhost:8080 and sign in as `root` with `gitlab_root_password`. Create personal GitLab accounts for teammates from the Admin area.

### Useful commands

| Where | Command |
|---|---|
| laptop | `gcloud compute instance-groups managed list-instances vns-app --zone us-central1-a` (app VMs and their health) |
| laptop | `gcloud compute instance-groups managed rolling-action replace vns-app --zone us-central1-a --max-surge 1 --max-unavailable 0` (recreate VMs with the current `:stable`) |
| laptop | `gcloud compute backend-services get-health vns-app --global` (what the LB sees) |
| any VM | `sudo journalctl -u google-startup-scripts` (startup log) |
| App VM | `sudo docker logs -f app`, `mountpoint /srv/uploads` |
| DB VM | `sudo docker compose -f /opt/db/compose.yml ps`, `sudo backup-db` (backup now) |
| GitLab | `sudo journalctl -u gitlab-bootstrap -f` (GitLab setup log), done when `/root/.bootstrap-done` exists |
| GitLab | `sudo /usr/local/bin/sync-github` (sync now), `/var/log/sync-github.log` |

## Cost

The load balancer's forwarding rules cost about $18 a month, plus a small charge per GB served. Cloud DNS costs about $0.20 a month per zone. Every VM is paid from credits: the Always Free e2-micro is no longer used.

## Variables

| Name | Default | Description |
|---|---|---|
| `project_id` | – | GCP project ID |
| `region` / `zone` | `us-central1` / `-a` | Location |
| `name` | `vns` | Resource prefix, GitLab project and image name |
| `domain` | – | Site domain without `www` |
| `app_machine_type` / `app_disk_size` | `e2-medium` / `15` | App VMs |
| `app_min_size` / `app_max_size` | `1` / `3` | Autoscaling limits |
| `app_cpu_target` | `0.6` | Average CPU the autoscaler aims for |
| `scaling_schedules` | `{}` | Busy periods with a higher minimum (see [Autoscaling](#autoscaling)) |
| `time_zone` | `Europe/Kyiv` | Time zone of the schedules |
| `db_machine_type` / `db_disk_size` | `e2-medium` / `30` | DB VM |
| `db_private_ip` | `10.0.2.3` | DB VM's static private IP |
| `gitlab_machine_type` / `gitlab_disk_size` | `e2-standard-2` / `40` | GitLab VM |
| `team_emails` | `[]` | Google accounts allowed into GitLab over IAP |
| `gitlab_root_password` | – | GitLab root password (8+ chars, not a common word, no `'`) |
| `github_repo` | this repo | Public repo synced into GitLab |
| `dockerhub_user` / `dockerhub_token` | – | Docker Hub account the image is pushed to and pulled with (public repo `<user>/vns`) |
| `backup_retention_days` | `30` | Backup lifetime |
| `db_password` / `app_secret` | – | Postgres password, backend JWT secret |
| `anthropic_api_key` / `gemini_api_key` | `""` | Optional AI keys |
| `openrouter_api_key` / `openrouter_model` | `""` / `anthropic/claude-haiku-5.5` | Optional OpenRouter key and model (used if no Anthropic or Gemini key) |

## Security notes

- Secrets (DB password, Docker Hub token, GitLab root password) are in the Terraform state and VM metadata in plain text. Keep `terraform.tfstate` and `terraform.tfvars` out of git (both are ignored).
- Anyone who can run CI jobs on GitLab can use Docker on the GitLab VM and manage the project's Compute Engine instances through its service account.
- Postgres accepts connections only from VMs tagged `app`; it has no public IP.
- If the GCP project belongs to an organization and teammates use outside accounts (e.g. Gmail), they also need `roles/compute.osLoginExternalUser` at organization level.
