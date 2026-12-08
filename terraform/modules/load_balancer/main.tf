# Static public IP, kept across VM stops and replacements
resource "google_compute_address" "lb" {
  name    = "${var.name}-lb-ip"
  address = var.public_ip
}

resource "google_compute_instance" "lb" {
  name         = "${var.name}-lb"
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["lb"]

  boot_disk {
    initialize_params {
      image = var.image
      size  = var.root_disk_size
      type  = "pd-standard" # free tier covers standard disk only
    }
  }

  network_interface {
    subnetwork = var.subnet_id
    access_config {
      nat_ip = google_compute_address.lb.address
    }
  }

  metadata_startup_script = templatefile("${path.module}/startup.sh", {
    app_ip = var.app_ip
    domain = var.domain
    email  = var.letsencrypt_email
  })
}
