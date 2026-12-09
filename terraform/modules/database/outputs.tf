output "private_ip" {
  value = google_compute_address.db.address
}

output "startup_script" {
  value     = local.startup_script
  sensitive = true
}
