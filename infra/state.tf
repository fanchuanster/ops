/*
 * Terraform state, in a bucket of its own (backend.tf).
 *
 * State holds every credential this configuration issues, the deployer
 * token among them, so it lives where only the state_backend token
 * (tokens.tf) can read it. The app's storage token is scoped to the
 * artifacts bucket and cannot see it.
 *
 * Terraform manages the bucket that holds its own state. prevent_destroy
 * makes `terraform destroy` stop at a plan error rather than delete it.
 */

resource "cloudflare_r2_bucket" "state" {
  account_id    = var.account_id
  name          = "noblesee${local.suffix}-tfstate"
  location      = var.r2_location
  storage_class = "Standard"

  lifecycle {
    prevent_destroy = true
  }
}
