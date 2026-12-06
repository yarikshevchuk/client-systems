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

  metadata = {
    enable-oslogin = "TRUE"
  }

  metadata_startup_script = templatefile("${path.module}/startup.sh", {
    project            = var.name
    root_password      = var.root_password
    github_repo        = var.github_repo
    image              = var.image_name
    dockerhub_user     = var.dockerhub_user
    dockerhub_token    = var.dockerhub_token
    app_ip             = var.app_ip
    deploy_private_key = trimspace(var.deploy_private_key)
  })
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
