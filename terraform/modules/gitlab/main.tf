# The pipeline deploys by replacing app VMs through gcloud
resource "google_service_account" "gitlab" {
  account_id   = "${var.name}-gitlab"
  display_name = "GitLab VM"
}

resource "google_project_iam_member" "deployer" {
  project = var.project_id
  role    = "roles/compute.instanceAdmin.v1"
  member  = "serviceAccount:${google_service_account.gitlab.email}"
}

# Replacing VMs in a group with autohealing also needs the health check
resource "google_project_iam_custom_role" "deployer" {
  role_id     = "${var.name}Deployer"
  title       = "VNS deployer: use health checks"
  permissions = ["compute.healthChecks.use", "compute.healthChecks.useReadOnly"]
}

resource "google_project_iam_member" "deployer_health_checks" {
  project = var.project_id
  role    = google_project_iam_custom_role.deployer.id
  member  = "serviceAccount:${google_service_account.gitlab.email}"
}

resource "google_service_account_iam_member" "deployer" {
  service_account_id = var.app_service_account
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.gitlab.email}"
}

resource "google_compute_instance" "gitlab" {
  name         = "${var.name}-gitlab"
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["gitlab"]

  boot_disk {
    initialize_params {
      image = var.image
      size  = var.disk_size
    }
  }

  network_interface {
    subnetwork = var.subnet_id
  }

  service_account {
    email  = google_service_account.gitlab.email
    scopes = ["cloud-platform"]
  }
  allow_stopping_for_update = true

  metadata = {
    enable-oslogin = "TRUE"
  }

  metadata_startup_script = templatefile("${path.module}/startup.sh", {
    project         = var.name
    root_password   = var.root_password
    github_repo     = var.github_repo
    image           = var.image_name
    dockerhub_user  = var.dockerhub_user
    dockerhub_token = var.dockerhub_token
  })

  # The script only runs on first boot; editing it must not reinstall GitLab
  lifecycle {
    ignore_changes = [metadata_startup_script]
  }
}

# Team access: IAP tunnel + OS Login on this VM only
resource "google_iap_tunnel_instance_iam_member" "team" {
  for_each = toset(var.team_emails)
  zone     = var.zone
  instance = google_compute_instance.gitlab.name
  role     = "roles/iap.tunnelResourceAccessor"
  member   = "user:${each.value}"
}

resource "google_compute_instance_iam_member" "team" {
  for_each      = toset(var.team_emails)
  zone          = var.zone
  instance_name = google_compute_instance.gitlab.name
  role          = "roles/compute.osLogin"
  member        = "user:${each.value}"
}

# Lets gcloud look up the VM before connecting
resource "google_project_iam_member" "team_viewer" {
  for_each = toset(var.team_emails)
  project  = var.project_id
  role     = "roles/compute.viewer"
  member   = "user:${each.value}"
}
