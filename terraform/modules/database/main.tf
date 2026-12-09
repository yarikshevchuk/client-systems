resource "google_service_account" "db" {
  account_id   = "${var.name}-db"
  display_name = "DB VM"
}

resource "google_storage_bucket_iam_member" "backups" {
  bucket = var.backup_bucket
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.db.email}"
}

# Fixed private IP the app instances connect to
resource "google_compute_address" "db" {
  name         = "${var.name}-db-ip"
  address_type = "INTERNAL"
  subnetwork   = var.subnet_id
  address      = var.private_ip
}

resource "google_compute_instance" "db" {
  name         = "${var.name}-db"
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["db"]

  boot_disk {
    initialize_params {
      image = var.image
      size  = var.disk_size
    }
  }

  network_interface {
    subnetwork = var.subnet_id
    network_ip = google_compute_address.db.address
  }

  service_account {
    email  = google_service_account.db.email
    scopes = ["cloud-platform"]
  }

  metadata_startup_script = templatefile("${path.module}/startup.sh", {
    bucket      = var.backup_bucket
    db_password = var.db_password
  })
}
