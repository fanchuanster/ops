/*
 * The site is served from mini2 through this tunnel (openspec change
 * move-books-to-mini2). cloudflared runs in the NobleSee compose stack on
 * mini2 and dials out, so no port is open on the home network.
 *
 * The ingress is managed here (config_src = "cloudflare"), not in a file
 * on mini2, so a hostname change is a reviewed plan rather than an edit on
 * a machine at home. `app:3000` is the compose service name on the
 * stack's own network.
 *
 * The cutover is two applies, never one. The Worker custom domain and the
 * tunnel CNAME claim the same hostname, and Terraform does not order the
 * destroy of one resource before the create of another unrelated one:
 *
 *   1. worker_deployed  = false   (detaches the Worker; the site is down)
 *   2. serve_from_mini2 = true    (creates the CNAME; the site is back)
 */

resource "cloudflare_zero_trust_tunnel_cloudflared" "site" {
  account_id = var.account_id
  name       = "noblesee${local.suffix}-mini2"
  config_src = "cloudflare"
}

locals {
  tunnel_hostnames = compact([
    var.serve_from_mini2 ? local.hostname : "",
    var.rehearsal_hostname,
  ])
}

resource "cloudflare_zero_trust_tunnel_cloudflared_config" "site" {
  account_id = var.account_id
  tunnel_id  = cloudflare_zero_trust_tunnel_cloudflared.site.id

  config = {
    ingress = concat(
      [for host in local.tunnel_hostnames : { hostname = host, service = "http://app:3000" }],
      [{ service = "http_status:404" }],
    )
  }
}

resource "cloudflare_dns_record" "tunnel" {
  for_each = toset(local.tunnel_hostnames)

  zone_id = var.zone_id
  name    = each.value
  type    = "CNAME"
  content = "${cloudflare_zero_trust_tunnel_cloudflared.site.id}.cfargotunnel.com"
  proxied = true
  ttl     = 1
  comment = "Managed by Terraform — NobleSee served from mini2 through its tunnel."
}

data "cloudflare_zero_trust_tunnel_cloudflared_token" "site" {
  account_id = var.account_id
  tunnel_id  = cloudflare_zero_trust_tunnel_cloudflared.site.id
}
