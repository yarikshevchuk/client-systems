variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "us-central1"
}

variable "zone" {
  description = "GCP zone"
  type        = string
  default     = "us-central1-a"
}

variable "name" {
  description = "Name prefix for all resources"
  type        = string
  default     = "vns"
}

variable "public_cidr" {
  description = "Public subnet CIDR"
  type        = string
  default     = "10.0.1.0/24"
}

variable "private_cidr" {
  description = "Private subnet CIDR"
  type        = string
  default     = "10.0.2.0/24"
}

variable "image" {
  description = "Boot image for all VMs"
  type        = string
  default     = "debian-cloud/debian-12"
}

variable "lb_machine_type" {
  description = "Load balancer instance type (e2-micro is free tier)"
  type        = string
  default     = "e2-micro"
}

variable "lb_public_ip" {
  description = "Current LB IP to keep when reserving it (optional)"
  type        = string
  default     = null
}

variable "domain" {
  description = "Site domain without www, e.g. example.com"
  type        = string
}

variable "letsencrypt_email" {
  description = "Email for Let's Encrypt certificate notices"
  type        = string
}

variable "lb_disk_size" {
  description = "Load balancer root disk, GB"
  type        = number
  default     = 12
}

variable "app_private_ip" {
  description = "App VM private IP (inside private_cidr)"
  type        = string
  default     = "10.0.2.2"
}

variable "app_machine_type" {
  description = "App instance type"
  type        = string
  default     = "e2-medium"
}

variable "app_disk_size" {
  description = "App root disk incl. DB data, GB"
  type        = number
  default     = 30
}

variable "gitlab_machine_type" {
  description = "GitLab instance type (needs 8 GB RAM)"
  type        = string
  default     = "e2-standard-2"
}

variable "gitlab_disk_size" {
  description = "GitLab root disk, GB"
  type        = number
  default     = 40
}

variable "team_emails" {
  description = "Google accounts allowed to reach GitLab over IAP"
  type        = list(string)
  default     = []
}

variable "gitlab_root_password" {
  description = "GitLab root password (8+ chars, not a common word)"
  type        = string
  sensitive   = true
}

variable "github_repo" {
  description = "Public GitHub repo synced into GitLab"
  type        = string
  default     = "https://github.com/yarikshevchuk/client-systems.git"
}

variable "dockerhub_user" {
  description = "Docker Hub username"
  type        = string
}

variable "dockerhub_token" {
  description = "Docker Hub access token (read & write)"
  type        = string
  sensitive   = true
}

variable "backup_retention_days" {
  description = "Days to keep DB backups"
  type        = number
  default     = 30
}

variable "db_password" {
  description = "Postgres password"
  type        = string
  sensitive   = true
}

variable "app_secret" {
  description = "Backend JWT secret"
  type        = string
  sensitive   = true
}

variable "anthropic_api_key" {
  description = "Anthropic API key (optional)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "gemini_api_key" {
  description = "Gemini API key (optional)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "openrouter_api_key" {
  description = "OpenRouter API key (optional)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "openrouter_model" {
  description = "OpenRouter model id (paid, about $0.001 per agent message); models ending in :free cost nothing but are slower and rate-limited"
  type        = string
  default     = "anthropic/claude-haiku-5.5"
}
