module "network" {
  source       = "./modules/network"
  name         = var.name
  region       = var.region
  public_cidr  = var.public_cidr
  private_cidr = var.private_cidr
}

module "firewall" {
  source       = "./modules/firewall"
  name         = var.name
  vpc_name     = module.network.vpc_name
  public_cidr  = var.public_cidr
  private_cidr = var.private_cidr
}

module "backups" {
  source         = "./modules/backups"
  project_id     = var.project_id
  name           = var.name
  region         = var.region
  retention_days = var.backup_retention_days
}

module "database" {
  source        = "./modules/database"
  name          = var.name
  zone          = var.zone
  machine_type  = var.db_machine_type
  image         = var.image
  disk_size     = var.db_disk_size
  subnet_id     = module.network.private_subnet_id
  private_ip    = var.db_private_ip
  backup_bucket = module.backups.bucket_name
  db_password   = var.db_password
}

module "app" {
  source             = "./modules/app"
  project_id         = var.project_id
  name               = var.name
  region             = var.region
  zone               = var.zone
  machine_type       = var.app_machine_type
  image              = var.image
  disk_size          = var.app_disk_size
  subnet_id          = module.network.private_subnet_id
  min_size           = var.app_min_size
  max_size           = var.app_max_size
  cpu_target         = var.app_cpu_target
  scaling_schedules  = var.scaling_schedules
  time_zone          = var.time_zone
  image_name         = "${var.dockerhub_user}/${var.name}"
  dockerhub_user     = var.dockerhub_user
  dockerhub_token    = var.dockerhub_token
  db_host            = module.database.private_ip
  db_password        = var.db_password
  app_secret         = var.app_secret
  anthropic_api_key  = var.anthropic_api_key
  gemini_api_key     = var.gemini_api_key
  openrouter_api_key = var.openrouter_api_key
  openrouter_model   = var.openrouter_model
}

# Keep the existing service account when the app VM became an instance group
moved {
  from = module.app_server.google_service_account.app
  to   = module.app.google_service_account.app
}

module "gitlab" {
  source              = "./modules/gitlab"
  project_id          = var.project_id
  name                = var.name
  zone                = var.zone
  machine_type        = var.gitlab_machine_type
  image               = var.image
  disk_size           = var.gitlab_disk_size
  subnet_id           = module.network.private_subnet_id
  team_emails         = var.team_emails
  root_password       = var.gitlab_root_password
  github_repo         = var.github_repo
  image_name          = "${var.dockerhub_user}/${var.name}"
  dockerhub_user      = var.dockerhub_user
  dockerhub_token     = var.dockerhub_token
  app_service_account = module.app.service_account
}

module "load_balancer" {
  source          = "./modules/load_balancer"
  name            = var.name
  domain          = var.domain
  instance_group  = module.app.instance_group
  health_check_id = module.app.health_check_id
}

module "dns" {
  source = "./modules/dns"
  name   = var.name
  domain = var.domain
  ip     = module.load_balancer.public_ip
}
