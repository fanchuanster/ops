# Inbound mail for the zone, by Cloudflare Email Routing: addresses here
# forward to the owner's own inbox. Only tax@ exists, because the tax
# portal's privacy notice names it as the contact for privacy questions
# and complaints; an address the law points clients to must reach a
# person. Sending (Resend, the send. records in dns.tf) is unaffected:
# routing adds MX and SPF records on the apex only.
#
# The destination must be verified once: Cloudflare emails it a link.
# Until it is clicked, mail to tax@ is rejected, not lost silently.
#
# The shared API token cannot manage Email Routing, so these resources
# use the cloudflare.mail provider (providers.tf) with a token of their
# own, scoped to Email Routing and this zone's DNS. Minting it needed the
# owner's own apply (2026-12-05). On a fresh state, apply
# -target=cloudflare_account_token.mail first.

locals {
  email_routing_addresses_write = "e4589eb09e63436686cd64252a3aebeb"
  email_routing_rules_write     = "79b3ec0d10ce4148a8f8bdc0cc5f97f2"
  dns_write                     = "4755a26eedb94da69e1066d98aa820be"
  zone_settings_write           = "3030687196b94b638145a3953da2b699"
}

resource "cloudflare_account_token" "mail" {
  provider   = cloudflare.token_admin
  account_id = var.account_id
  name       = "noblesee-mail-routing"

  policies = [
    {
      effect            = "allow"
      permission_groups = [{ id = local.email_routing_addresses_write }]
      resources         = jsonencode({ "com.cloudflare.api.account.${var.account_id}" = "*" })
    },
    {
      effect = "allow"
      permission_groups = [
        { id = local.email_routing_rules_write },
        { id = local.dns_write },
        { id = local.zone_settings_write },
      ]
      resources = jsonencode({ "com.cloudflare.api.account.zone.${var.zone_id}" = "*" })
    },
  ]
}

resource "cloudflare_email_routing_dns" "zone" {
  provider = cloudflare.mail
  zone_id  = var.zone_id
}

resource "cloudflare_email_routing_address" "owner" {
  provider   = cloudflare.mail
  account_id = var.account_id
  email      = var.mail_forward_to
}

resource "cloudflare_email_routing_rule" "tax" {
  provider = cloudflare.mail
  zone_id  = var.zone_id
  name     = "tax@ to the owner"
  enabled  = true

  matchers = [{ type = "literal", field = "to", value = "tax@${var.domain}" }]
  actions  = [{ type = "forward", value = [cloudflare_email_routing_address.owner.email] }]
}
