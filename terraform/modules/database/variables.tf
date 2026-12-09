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

variable "backup_bucket" {
  description = "Bucket for DB backups"
  type        = string
}

variable "db_password" {
  description = "Postgres password"
  type        = string
  sensitive   = true
}
