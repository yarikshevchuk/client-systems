resource "google_service_account" "app" {
  account_id   = "${var.name}-app"
  display_name = "App VMs"
}

# Uploaded files, shared by all app VMs (mounted with gcsfuse)
resource "google_storage_bucket" "uploads" {
  name                        = "${var.project_id}-${var.name}-uploads"
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true
}

resource "google_storage_bucket_iam_member" "uploads" {
  bucket = google_storage_bucket.uploads.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.app.email}"
}

resource "google_compute_instance_template" "app" {
  name_prefix  = "${var.name}-app-"
  machine_type = var.machine_type
  tags         = ["app"]

  disk {
    source_image = var.image
    disk_size_gb = var.disk_size
    boot         = true
    auto_delete  = true
  }

  network_interface {
    subnetwork = var.subnet_id
  }

  service_account {
    email  = google_service_account.app.email
    scopes = ["cloud-platform"]
  }

  metadata = {
    startup-script = templatefile("${path.module}/startup.sh", {
      image              = var.image_name
      uploads_bucket     = google_storage_bucket.uploads.name
      db_host            = var.db_host
      db_password        = var.db_password
      app_secret         = var.app_secret
      anthropic_api_key  = var.anthropic_api_key
      gemini_api_key     = var.gemini_api_key
      openrouter_api_key = var.openrouter_api_key
      openrouter_model   = var.openrouter_model
      dockerhub_user     = var.dockerhub_user
      dockerhub_token    = var.dockerhub_token
    })
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "google_compute_health_check" "app" {
  name                = "${var.name}-app-health"
  check_interval_sec  = 10
  timeout_sec         = 5
  healthy_threshold   = 2
  unhealthy_threshold = 3

  http_health_check {
    port         = 80
    request_path = "/api/health"
  }
}

resource "google_compute_instance_group_manager" "app" {
  name               = "${var.name}-app"
  zone               = var.zone
  base_instance_name = "${var.name}-app"

  version {
    instance_template = google_compute_instance_template.app.id
  }

  named_port {
    name = "http"
    port = 80
  }

  # Recreate VMs whose app stops answering; give new ones time to install and start
  auto_healing_policies {
    health_check      = google_compute_health_check.app.id
    initial_delay_sec = 300
  }

  # Template changes roll out one new VM at a time, without dropping capacity
  update_policy {
    type                  = "PROACTIVE"
    minimal_action        = "REPLACE"
    max_surge_fixed       = 1
    max_unavailable_fixed = 0
  }
}

resource "google_compute_autoscaler" "app" {
  name   = "${var.name}-app"
  zone   = var.zone
  target = google_compute_instance_group_manager.app.id

  autoscaling_policy {
    min_replicas    = var.min_size
    max_replicas    = var.max_size
    cooldown_period = 240

    cpu_utilization {
      target = var.cpu_target
    }

    # Extra VMs booked ahead for known busy periods, e.g. exam sessions
    dynamic "scaling_schedules" {
      for_each = var.scaling_schedules
      content {
        name                  = scaling_schedules.key
        schedule              = scaling_schedules.value.schedule
        duration_sec          = scaling_schedules.value.duration_hours * 3600
        min_required_replicas = scaling_schedules.value.min_size
        time_zone             = var.time_zone
      }
    }
  }
}
