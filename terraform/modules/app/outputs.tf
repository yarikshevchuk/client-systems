output "instance_group" {
  value = google_compute_instance_group_manager.app.instance_group
}

output "group_name" {
  value = google_compute_instance_group_manager.app.name
}

output "health_check_id" {
  value = google_compute_health_check.app.id
}

output "uploads_bucket" {
  value = google_storage_bucket.uploads.name
}

output "service_account" {
  value = google_service_account.app.name
}
