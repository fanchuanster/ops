variable "account_id" {
  description = "Cloudflare account that owns the R2 bucket, the tunnel and, until teardown, the D1 database and Worker."
  type        = string
}

variable "zone_id" {
  description = "Cloudflare zone for noblesee.com."
  type        = string
}

variable "domain" {
  description = "Zone apex. The site is served on books.<domain>; the apex itself points nowhere."
  type        = string
  default     = "noblesee.com"
}

variable "environment" {
  description = "Deployment environment. Names are suffixed with it so a non-production apply can never collide with production."
  type        = string
  default     = "production"

  validation {
    condition     = contains(["production", "staging"], var.environment)
    error_message = "environment must be production or staging."
  }
}

variable "r2_location" {
  description = "Location hint for the R2 bucket. Cloudflare places data near this region; it is a hint, not a guarantee."
  type        = string
  default     = "APAC"
}

variable "email_dns_records" {
  description = <<-EOT
    DNS records that prove NobleSee may send mail as the domain.

    Kindle delivery emails the book to the reader's @kindle.com address,
    and Amazon drops anything that fails SPF/DKIM. The exact records are
    issued by the mail provider when the sending domain is verified, so
    they cannot be written here in advance — paste them in once Resend
    shows them.

    Empty by default: the site runs perfectly well without Kindle
    delivery, and an unverified sending domain is worse than none at all
    because it produces mail that silently disappears.

    Example:

      email_dns_records = [
        { name = "send",              type = "MX",  content = "feedback-smtp.eu-west-1.amazonses.com", priority = 10 },
        { name = "send",              type = "TXT", content = "v=spf1 include:amazonses.com ~all" },
        { name = "resend._domainkey", type = "TXT", content = "p=MIGfMA0GCSq..." },
      ]
  EOT
  type = list(object({
    name     = string
    type     = string
    content  = string
    priority = optional(number)
  }))
  default = []
}

variable "mail_forward_to" {
  description = "The owner's inbox that the zone's routed addresses (tax@) forward to. Kept in terraform.tfvars, out of the repo."
  type        = string
}

variable "serve_from_mini2" {
  description = "Point the public hostname at the mini2 tunnel instead of the Worker. Flip only after worker_deployed is false, in a separate apply (tunnel.tf)."
  type        = bool
  default     = false

  validation {
    condition     = !(var.serve_from_mini2 && var.worker_deployed)
    error_message = "serve_from_mini2 needs worker_deployed = false, applied first: both claim the same hostname."
  }
}

variable "rehearsal_hostname" {
  description = "Optional extra hostname routed to mini2 for rehearsing before cutover, e.g. mini2-books.noblesee.com. Empty for none."
  type        = string
  default     = ""
}

variable "token_admin_api_token" {
  description = "A user-owned token with Account API Tokens Edit, for the account tokens this configuration issues (tokens.tf). Set CLOUDFLARE_TOKEN_ADMIN_API_TOKEN in .env; infra/tf passes it here. Without it, plans read those tokens with the deployer and an apply that changes one fails."
  type        = string
  default     = null
  sensitive   = true
}
