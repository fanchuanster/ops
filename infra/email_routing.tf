# Inbound mail for the zone, by Cloudflare Email Routing: addresses here
# forward to the owner's own inbox. Only tax@ exists, because the tax
# portal's privacy notice names it as the contact for privacy questions
# and complaints; an address the law points clients to must reach a
# person. Sending (Resend, the send. records in dns.tf) is unaffected:
# routing adds MX and SPF records on the apex only.
#
# The destination must be verified once: Cloudflare emails it a link.
# Until it is clicked, mail to tax@ is rejected, not lost silently.

resource "cloudflare_email_routing_dns" "zone" {
  zone_id = var.zone_id
  name    = var.domain
}

resource "cloudflare_email_routing_address" "owner" {
  account_id = var.account_id
  email      = var.mail_forward_to
}

resource "cloudflare_email_routing_rule" "tax" {
  zone_id = var.zone_id
  name    = "tax@ to the owner"
  enabled = true

  matchers = [{ type = "literal", field = "to", value = "tax@${var.domain}" }]
  actions  = [{ type = "forward", value = [cloudflare_email_routing_address.owner.email] }]
}
