/*
 * Edge caching for the site served from mini2.
 *
 * Only Next's build assets are cached: their names carry a content hash,
 * so a cached copy can never be stale. Everything else bypasses the cache
 * explicitly. Pages render differently for a signed-in reader, and covers
 * are answered per viewer (an editor sees covers of books readers cannot),
 * so caching either by URL could hand one person's response to another.
 */
locals {
  site_hosts_expression = "{${join(" ", [for h in local.tunnel_hostnames : "\"${h}\""])}}"
}

resource "cloudflare_ruleset" "cache" {
  count = length(local.tunnel_hostnames) > 0 ? 1 : 0

  zone_id = var.zone_id
  name    = "noblesee cache rules"
  kind    = "zone"
  phase   = "http_request_cache_settings"

  rules = [
    {
      description = "Cache hashed build assets"
      expression  = "(http.host in ${local.site_hosts_expression} and starts_with(http.request.uri.path, \"/_next/static/\"))"
      action      = "set_cache_settings"
      action_parameters = {
        cache = true
        edge_ttl = {
          mode    = "override_origin"
          default = 2592000
        }
        browser_ttl = {
          mode = "respect_origin"
        }
      }
    },
    {
      description = "Never cache anything else on the site"
      expression  = "(http.host in ${local.site_hosts_expression} and not starts_with(http.request.uri.path, \"/_next/static/\"))"
      action      = "set_cache_settings"
      action_parameters = {
        cache = false
      }
    },
  ]
}
