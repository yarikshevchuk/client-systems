output "name" {
  value = google_compute_instance.gitlab.name
}

output "private_ip" {
  value = google_compute_instance.gitlab.network_interface[0].network_ip
}
