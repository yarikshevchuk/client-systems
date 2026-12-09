variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "name" {
  description = "Name prefix"
  type        = string
}

variable "region" {
  description = "Region for the uploads bucket"
  type        = string
}

variable "zone" {
  description = "Zone of the instance group"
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
  description = "Root disk size, GB"
  type        = number
}

variable "subnet_id" {
  description = "Private subnet ID"
  type        = string
}

variable "min_size" {
  description = "Minimum number of app VMs"
  type        = number
}

variable "max_size" {
  description = "Maximum number of app VMs"
  type        = number
}

variable "cpu_target" {
  description = "Average CPU load the autoscaler keeps, 0-1"
  type        = number
}

variable "scaling_schedules" {
  description = "Busy periods with a higher minimum size"
  type = map(object({
    schedule       = string
    duration_hours = number
    min_size       = number
  }))
}

variable "time_zone" {
  description = "Time zone of the schedules"
  type        = string
}

variable "image_name" {
  description = "Docker Hub image, e.g. user/vns"
  type        = string
}

variable "dockerhub_user" {
  description = "Docker Hub user (authenticated pulls have higher limits)"
  type        = string
}

variable "dockerhub_token" {
  description = "Docker Hub access token"
  type        = string
  sensitive   = true
}

variable "db_host" {
  description = "Postgres private IP"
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
