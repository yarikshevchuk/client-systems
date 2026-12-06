variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "name" {
  description = "Name prefix, also the GitLab project name"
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
  description = "Root disk size, GB"
  type        = number
}

variable "subnet_id" {
  description = "Private subnet ID"
  type        = string
}

variable "team_emails" {
  description = "Google accounts allowed to reach GitLab over IAP"
  type        = list(string)
}

variable "root_password" {
  description = "GitLab root password"
  type        = string
  sensitive   = true
}

variable "github_repo" {
  description = "GitHub repo synced into GitLab"
  type        = string
}

variable "image_name" {
  description = "Docker Hub image, e.g. user/vns"
  type        = string
}

variable "dockerhub_user" {
  description = "Docker Hub username"
  type        = string
}

variable "dockerhub_token" {
  description = "Docker Hub access token"
  type        = string
  sensitive   = true
}

variable "app_ip" {
  description = "Private IP of the app VM"
  type        = string
}

variable "deploy_private_key" {
  description = "SSH key used to deploy to the app VM"
  type        = string
  sensitive   = true
}
