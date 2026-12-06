/*
 * The two credentials infra/tf itself runs with, managed here so that
 * what Terraform may do is a reviewed diff rather than a dashboard edit.
 *
 * deployer      CLOUDFLARE_API_TOKEN in .env: the provider's token.
 * state_backend CLOUDFLARE_S3_* in .env: read and write on the state
 *               bucket only (state.tf).
 *
 * Both are Terraform managing the credential it runs with. Changing a
 * policy updates the token in place and keeps its value, which is fine.
 * Anything that would REPLACE one (a rename, a different account) would
 * revoke the credential mid-apply and lock Terraform out, so
 * prevent_destroy turns that into a plan error. If it ever has to
 * happen, create the successor alongside, switch .env to it, then remove
 * the old one.
 *
 * The values are in state, which is why state has a bucket of its own
 * that no other credential can read.
 *
 * Cloudflare refuses to let a token that was itself made by a token
 * manage tokens ("sub-token is not allowed to have permissions to manage
 * other tokens"). So the deployer can READ tokens, which is all a plan
 * needs, and every account token here is created and changed through
 * the token_admin provider instead: a user-owned token with Account API
 * Tokens Edit, made in the dashboard, kept in .env as
 * CLOUDFLARE_TOKEN_ADMIN_API_TOKEN. It is the bootstrap and the recovery
 * path, and is needed only for an apply that touches a token.
 */

locals {
  account_scope = { "com.cloudflare.api.account.${var.account_id}" = "*" }
  zone_scope    = { "com.cloudflare.api.account.zone.${var.zone_id}" = "*" }

  deployer_account_permissions = {
    account_api_tokens_read = "eb56a6953c034b9d97dd838155666f06"
    account_settings_read   = "c1fde68c7bcc44588cbb6ddbc16d6480"
    cloudflare_tunnel_write = "c07321b023e944ff818fec44d8203567"
    d1_write                = "09b2857d1c31407795e75e3fed8617a1"
    r2_storage_write        = "bf7481a1826f439697cb59a20b22293e"
    workers_scripts_write   = "e086da7e2179491d91ee5f35b3ca210a"
  }

  deployer_zone_permissions = {
    cache_settings_write        = "9ff81cbbe65c400b97d92c3c1033cab6"
    dns_write                   = "4755a26eedb94da69e1066d98aa820be"
    dynamic_url_redirects_write = "74e1036f577a48528b78d2413b40538d"
    workers_routes_write        = "28f4b596e7d643029c524985477ae49a"
    zone_read                   = "c8fed203ed3043cba015a93ad1616f1f"
  }
}

resource "cloudflare_account_token" "deployer" {
  provider   = cloudflare.token_admin
  account_id = var.account_id
  name       = "noblesee${local.suffix}-terraform"

  policies = [
    {
      effect            = "allow"
      permission_groups = [for id in values(local.deployer_account_permissions) : { id = id }]
      resources         = jsonencode(local.account_scope)
    },
    {
      effect            = "allow"
      permission_groups = [for id in values(local.deployer_zone_permissions) : { id = id }]
      resources         = jsonencode(local.zone_scope)
    },
  ]

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_account_token" "state_backend" {
  provider   = cloudflare.token_admin
  account_id = var.account_id
  name       = "noblesee${local.suffix}-terraform-state"

  policies = [{
    effect = "allow"
    permission_groups = [
      { id = local.r2_bucket_item_read },
      { id = local.r2_bucket_item_write },
    ]
    resources = jsonencode({
      "com.cloudflare.edge.r2.bucket.${var.account_id}_default_${cloudflare_r2_bucket.state.name}" = "*"
    })
  }]

  lifecycle {
    prevent_destroy = true
  }
}
