# Google's load balancer and health checkers reach the app VMs from these ranges
resource "google_compute_firewall" "lb_to_app" {
  name          = "${var.name}-allow-lb-to-app"
  network       = var.vpc_name
  source_ranges = ["130.211.0.0/22", "35.191.0.0/16"]
  target_tags   = ["app"]

  allow {
    protocol = "tcp"
    ports    = ["80"]
  }
}

resource "google_compute_firewall" "app_to_db" {
  name        = "${var.name}-allow-app-to-db"
  network     = var.vpc_name
  source_tags = ["app"]
  target_tags = ["db"]

  allow {
    protocol = "tcp"
    ports    = ["5432"]
  }
}

# SSH only through Identity-Aware Proxy
resource "google_compute_firewall" "ssh" {
  name          = "${var.name}-allow-ssh-iap"
  network       = var.vpc_name
  source_ranges = ["35.235.240.0/20"]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

resource "google_compute_firewall" "icmp" {
  name          = "${var.name}-allow-icmp-internal"
  network       = var.vpc_name
  source_ranges = [var.public_cidr, var.private_cidr]

  allow {
    protocol = "icmp"
  }
}
