resource "google_project_service" "dns" {
  service            = "dns.googleapis.com"
  disable_on_destroy = false
}

# Point the domain's registrar at this zone's name servers
resource "google_dns_managed_zone" "main" {
  name     = "${var.name}-zone"
  dns_name = "${var.domain}."

  depends_on = [google_project_service.dns]
}

resource "google_dns_record_set" "apex" {
  managed_zone = google_dns_managed_zone.main.name
  name         = google_dns_managed_zone.main.dns_name
  type         = "A"
  ttl          = 300
  rrdatas      = [var.ip]
}

resource "google_dns_record_set" "www" {
  managed_zone = google_dns_managed_zone.main.name
  name         = "www.${google_dns_managed_zone.main.dns_name}"
  type         = "A"
  ttl          = 300
  rrdatas      = [var.ip]
}
