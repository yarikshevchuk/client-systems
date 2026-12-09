output "lb_public_ip" {
  description = "Load balancer IP the domain points to"
  value       = module.load_balancer.public_ip
}

output "db_private_ip" {
  value = module.database.private_ip
}

output "app_group" {
  value = module.app.group_name
}

output "uploads_bucket" {
  value = module.app.uploads_bucket
}

output "gitlab_private_ip" {
  value = module.gitlab.private_ip
}

output "backup_bucket" {
  value = module.backups.bucket_name
}

output "gitlab_tunnel" {
  description = "Run, then open http://localhost:8080"
  value       = "gcloud compute ssh ${module.gitlab.name} --zone ${var.zone} --tunnel-through-iap -- -N -L 8080:localhost:8080"
}

output "site_url" {
  value = "https://${var.domain}"
}

output "name_servers" {
  description = "Set these at the domain registrar"
  value       = module.dns.name_servers
}

output "db_startup_script" {
  description = "Current DB VM script, for pushing changes with gcloud"
  value       = module.database.startup_script
  sensitive   = true
}
