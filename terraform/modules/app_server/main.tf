resource "google_service_account" "app" {
  account_id   = "${var.name}-app"
  display_name = "App VM"
}

resource "google_storage_bucket_iam_member" "backups" {
  bucket = var.backup_bucket
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.app.email}"
}

# Fixed private IP, so replacing the VM doesn't change the LB and GitLab configs
resource "google_compute_address" "app" {
  name         = "${var.name}-app-ip"
  address_type = "INTERNAL"
  subnetwork   = var.subnet_id
  address      = var.private_ip
}

resource "google_compute_instance" "app" {
  name         = "${var.name}-app"
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["app"]

  boot_disk {
    initialize_params {
      image = var.image
      size  = var.disk_size
    }
  }

  network_interface {
    subnetwork = var.subnet_id
    network_ip = google_compute_address.app.address
  }

  service_account {
    email  = google_service_account.app.email
    scopes = ["cloud-platform"]
  }

  metadata_startup_script = templatefile("${path.module}/startup.sh", {
    image              = var.image_name
    bucket             = var.backup_bucket
    deploy_public_key  = var.deploy_public_key
    db_password        = var.db_password
    app_secret         = var.app_secret
    anthropic_api_key  = var.anthropic_api_key
    gemini_api_key     = var.gemini_api_key
    openrouter_api_key = var.openrouter_api_key
    openrouter_model   = var.openrouter_model
  })
}
