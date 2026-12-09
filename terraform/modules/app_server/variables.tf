variable "name" {
  description = "Name prefix"
  type        = string
}

variable "zone" {
  description = "GCP zone"
  type        = string
}

variable "machine_type" {
  description = "Instance type"
  type        = string
}

variable "image" {
  description = "Boot image"
  type        = string
}

variable "disk_size" {
  description = "Root disk size, GB (holds DB data)"
  type        = number
}

variable "subnet_id" {
  description = "Private subnet ID"
  type        = string
}

variable "private_ip" {
  description = "Static private IP in the private subnet"
  type        = string
}

variable "image_name" {
  description = "Docker Hub image, e.g. user/vns"
  type        = string
}

variable "backup_bucket" {
  description = "Bucket for DB backups"
  type        = string
}

variable "deploy_public_key" {
  description = "SSH key the pipeline deploys with"
  type        = string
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
  sensitive   = true
}

variable "gemini_api_key" {
  description = "Gemini API key (optional)"
  type        = string
  sensitive   = true
}

variable "openrouter_api_key" {
  description = "OpenRouter API key (optional)"
  type        = string
  sensitive   = true
}

variable "openrouter_model" {
  description = "OpenRouter model id"
  type        = string
}
