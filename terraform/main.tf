# SSH key the GitLab pipeline uses to deploy to the app VM
resource "tls_private_key" "deploy" {
  algorithm = "ED25519"
}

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

module "app_server" {
  source             = "./modules/app_server"
  name               = var.name
  zone               = var.zone
  machine_type       = var.app_machine_type
  image              = var.image
  disk_size          = var.app_disk_size
  subnet_id          = module.network.private_subnet_id
  private_ip         = var.app_private_ip
  image_name         = "${var.dockerhub_user}/${var.name}"
  backup_bucket      = module.backups.bucket_name
  deploy_public_key  = tls_private_key.deploy.public_key_openssh
  db_password        = var.db_password
  app_secret         = var.app_secret
  anthropic_api_key  = var.anthropic_api_key
  gemini_api_key     = var.gemini_api_key
  openrouter_api_key = var.openrouter_api_key
  openrouter_model   = var.openrouter_model
}

module "gitlab" {
  source             = "./modules/gitlab"
  project_id         = var.project_id
  name               = var.name
  zone               = var.zone
  machine_type       = var.gitlab_machine_type
  image              = var.image
  disk_size          = var.gitlab_disk_size
  subnet_id          = module.network.private_subnet_id
  team_emails        = var.team_emails
  root_password      = var.gitlab_root_password
  github_repo        = var.github_repo
  image_name         = "${var.dockerhub_user}/${var.name}"
  dockerhub_user     = var.dockerhub_user
  dockerhub_token    = var.dockerhub_token
  app_ip             = module.app_server.private_ip
  deploy_private_key = tls_private_key.deploy.private_key_openssh
}

module "load_balancer" {
  source            = "./modules/load_balancer"
  name              = var.name
  zone              = var.zone
  machine_type      = var.lb_machine_type
  image             = var.image
  root_disk_size    = var.lb_disk_size
  subnet_id         = module.network.public_subnet_id
  app_ip            = module.app_server.private_ip
  public_ip         = var.lb_public_ip
  domain            = var.domain
  letsencrypt_email = var.letsencrypt_email
}

module "dns" {
  source = "./modules/dns"
  name   = var.name
  domain = var.domain
  ip     = module.load_balancer.public_ip
}
