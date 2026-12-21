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
      "com.cloudflare.edge.r2.bucket.${var.account_id}_default_recirc-backups" = "*"
    })
  }]
}

output "openbao_backup_env" {
  description = "The BACKUP_R2_* lines for others/openbao/.env, written there by setup-backup.sh."
  sensitive   = true
  value = {
    BACKUP_R2_ENDPOINT          = "https://${var.account_id}.r2.cloudflarestorage.com"
    BACKUP_R2_ACCESS_KEY_ID     = cloudflare_account_token.openbao_backup.id
    BACKUP_R2_SECRET_ACCESS_KEY = sha256(cloudflare_account_token.openbao_backup.value)
  }
}
