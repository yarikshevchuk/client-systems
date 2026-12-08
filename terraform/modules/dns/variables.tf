variable "name" {
  description = "Name prefix"
  type        = string
}

variable "domain" {
  description = "Domain name, e.g. example.com"
  type        = string
}

variable "ip" {
  description = "Public IP the domain points to"
  type        = string
}
