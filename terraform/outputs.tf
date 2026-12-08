output "lb_public_ip" {
  description = "Static IP the domain points to"
  value       = module.load_balancer.public_ip
}

output "app_private_ip" {
  value = module.app_server.private_ip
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
