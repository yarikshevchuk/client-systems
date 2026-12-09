variable "name" {
  description = "Name prefix"
  type        = string
}

variable "domain" {
  description = "Site domain without www"
  type        = string
}

variable "instance_group" {
  description = "App instance group URL"
  type        = string
}

variable "health_check_id" {
  description = "App health check ID"
  type        = string
}
