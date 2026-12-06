variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "name" {
  description = "Name prefix"
  type        = string
}

variable "region" {
  description = "Bucket location"
  type        = string
}

variable "retention_days" {
  description = "Days to keep backups"
  type        = number
}
