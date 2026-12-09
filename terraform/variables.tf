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

variable "domain" {
  description = "Site domain without www, e.g. example.com"
  type        = string
}

variable "db_private_ip" {
  description = "DB VM private IP (inside private_cidr)"
  type        = string
  default     = "10.0.2.3"
}

variable "db_machine_type" {
  description = "DB instance type"
  type        = string
  default     = "e2-medium"
}

variable "db_disk_size" {
  description = "DB root disk, GB (holds DB data)"
  type        = number
  default     = 30
}

variable "app_machine_type" {
  description = "App instance type (4 GB RAM fits the RAG embedding model)"
  type        = string
  default     = "e2-medium"
}

variable "app_disk_size" {
  description = "App root disk, GB"
  type        = number
  default     = 15
}

variable "app_min_size" {
  description = "Minimum number of app VMs"
  type        = number
  default     = 1
}

variable "app_max_size" {
  description = "Maximum number of app VMs"
  type        = number
  default     = 3
}

variable "app_cpu_target" {
  description = "Average CPU load the autoscaler keeps, 0-1"
  type        = number
  default     = 0.6
}

variable "scaling_schedules" {
  description = "Busy periods (cron start, length, minimum VMs), e.g. exam sessions"
  type = map(object({
    schedule       = string
    duration_hours = number
    min_size       = number
  }))
  default = {}
}

variable "time_zone" {
  description = "Time zone of scaling_schedules"
  type        = string
  default     = "Europe/Kyiv"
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
