resource "cloudflare_r2_bucket" "openbao_backups" {
  account_id    = var.account_id
  name          = "openbao-backups${local.suffix}"
  location      = var.r2_location
  storage_class = "Standard"

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_r2_bucket_lifecycle" "openbao_backups" {
  account_id  = var.account_id
  bucket_name = cloudflare_r2_bucket.openbao_backups.name

  rules = [{
    id      = "expire-history"
    enabled = true
    conditions = {
      prefix = "history/"
    }
    delete_objects_transition = {
      condition = {
        type    = "Age"
        max_age = 7776000
      }
    }
  }]
}

resource "cloudflare_account_token" "openbao_backup" {
  provider   = cloudflare.token_admin
  account_id = var.account_id
  name       = "openbao${local.suffix}-backup"
  policies = [{
    effect = "allow"
    permission_groups = [
      { id = local.r2_bucket_item_read },
      { id = local.r2_bucket_item_write },
    ]
    resources = jsonencode({
      "com.cloudflare.edge.r2.bucket.${var.account_id}_default_${cloudflare_r2_bucket.openbao_backups.name}" = "*"
    })
  }]
}

output "openbao_backup_env" {
  description = "The BACKUP_R2_* lines for others/openbao/.env, written there by setup-backup.sh."
  sensitive   = true
  value = {
    BACKUP_R2_BUCKET            = cloudflare_r2_bucket.openbao_backups.name
    BACKUP_R2_ENDPOINT          = "https://${var.account_id}.r2.cloudflarestorage.com"
    BACKUP_R2_ACCESS_KEY_ID     = cloudflare_account_token.openbao_backup.id
    BACKUP_R2_SECRET_ACCESS_KEY = sha256(cloudflare_account_token.openbao_backup.value)
  }
}
