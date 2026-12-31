# NobleSee infrastructure

Terraform for the Cloudflare resources the site runs on: the R2 artifact
bucket, DNS, the tunnel that serves the site from mini2, its cache rules, the
application's bucket-scoped R2 token, and the tokens and state bucket Terraform
itself runs with. `openbao.tf` adds the R2 backup token of the shared
vault in `others/openbao`. The app's code runs on mini2 and is deployed with Docker
Compose (`apps/web/mini2/`), not from here.

## Credentials

Terraform runs with three credentials from OpenBao (`.env.template` in the repo root), and issues two
of them itself (`tokens.tf`):

| Name | What it is | Made by |
| --- | --- | --- |
| `CLOUDFLARE_API_TOKEN` | `noblesee-terraform`, the deployer: everything below | Terraform |
| `CLOUDFLARE_S3_*` | `noblesee-terraform-state`: read and write on the state bucket only | Terraform |
| `CLOUDFLARE_TOKEN_ADMIN_API_TOKEN` | A user-owned token with Account API Tokens — Edit | the dashboard |

Fill them from `./infra/tf output -json terraform_env` after an apply.

**Why a third, dashboard-made token.** Cloudflare refuses to let a token that
another token created manage tokens ("sub-token is not allowed to have
permissions to manage other tokens"). So the deployer can only *read* tokens,
which is all a plan needs, and every `cloudflare_account_token` here goes
through the `token_admin` provider, which uses the user-owned token. Only an
apply that creates or changes a token needs it. It is also the way back in if
the deployer is ever lost: put it in `CLOUDFLARE_API_TOKEN` as well and apply.

**What the deployer holds** is the `deployer_*_permissions` maps in `tokens.tf`.
Granting it something is a reviewed one-line diff and an apply with the admin
token present, never a dashboard edit. `./infra/check-token` probes them.

The provider token is never a Terraform variable, so it stays out of `.tfvars`
and state. The token values Terraform *issues* are in state, which is why state
has a bucket of its own.

### The bootstrap token (dashboard-made)

`CLOUDFLARE_TOKEN_ADMIN_API_TOKEN` is the one credential made by hand. It needs
Account API Tokens — Edit, and was the only token before 2026-12-05, so it
still carries the older permissions too. Trim it to Account API Tokens — Edit
if you like; nothing else uses them.

Editing a Cloudflare token **replaces** its permission list rather than adding
to it, so granting one permission can silently revoke another. Set them all in
a single edit.

Verify a token with:

```bash
./infra/check-token
```

It probes every API this configuration uses and names the dashboard permission
to grant for each failure. Terraform, by contrast, surfaces a missing
permission as a mid-apply failure on whichever resource happened to touch it
first, which says nothing useful about what to fix.

<details>
<summary>Equivalent by hand</summary>

```bash
others/openbao/with-env.sh . sh   # a shell with the credentials; leave it with exit
ACC=<account-id>; ZONE=<zone-id>
for p in "accounts/$ACC/r2/buckets" "accounts/$ACC/cfd_tunnel" \
         "accounts/$ACC/tokens" "zones/$ZONE/rulesets" \
         "zones/$ZONE/dns_records"; do
  printf '%-40s %s\n' "$p" \
    "$(curl -s -o /dev/null -w '%{http_code}' \
        -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
        "https://api.cloudflare.com/client/v4/$p")"
done
```

</details>

`200` is fine; `401`/`403` means that permission is missing. A token short of
one of these fails partway through an apply, leaving some resources created and
others not — Terraform recovers cleanly on the next run, but it is quicker to
check first.

## Usage

```bash
cp terraform.tfvars.example terraform.tfvars   # fill in account_id, zone_id
# CLOUDFLARE_API_TOKEN in OpenBao, scoped as above; others/openbao/login.sh first

./tf init
./tf plan
./tf apply
```

`infra/tf` is a thin wrapper around `terraform` — same subcommands and flags.
It reads them from OpenBao and fails with a usable message when the token is missing;
the provider's own error in that case is an unexplained authentication
failure. Bare `terraform -chdir=infra` works too if you export the token
yourself.

### Serving from mini2

books.noblesee.com is a CNAME to the tunnel (`tunnel.tf`); cloudflared on
mini2 dials out to it. Store the outputs in OpenBao under `noblesee/web` on the
machine you deploy from:

```bash
./infra/tf output -raw tunnel_token       # TUNNEL_TOKEN
./infra/tf output -json app_r2_env        # the four R2_* lines
```

To try a change on a spare hostname first, route it to mini2 as well:

```bash
./infra/tf apply -var rehearsal_hostname=mini2-books.noblesee.com
```

The site moved here from a Worker on 2026-12-06, between 02:02:55 and
02:04:42 UTC. The Worker was deleted the same day, so there is no rollback
to it; the final D1 export is `noblesee/backups/d1/d1-final-20261206T0203Z.sql`.

The app's R2 token is scoped to the artifacts bucket. Terraform state lives in
a separate bucket (see State), so the application cannot read it.

Cache rules cache only `/_next/static/*`, whose names carry a content hash,
and bypass everything else. Pages and covers are answered per viewer and must
never be cached by URL.

## Decisions worth knowing

**The bucket is private, and stays that way.** There is no public-access
resource in `r2.tf` on purpose. Every artifact is reached through a short-lived
signed URL or streamed by the app after a server-side authorization
decision. A public bucket would defeat the rights, staged-release and
download-limit rules in one step.

**CORS is scoped to the site's origin, not `*`.** These objects are
access-controlled; a wildcard would let any page on the internet read a signed
URL's response if it ever obtained one.

**Lifecycle rules sweep `conversion/` only.** Anything under `books/` is the
product of OCR, proofreading and human review — the expensive part of this
project — and must never be aged out by a storage rule.

## State

In R2, at `s3://noblesee-tfstate/tf/terraform.tfstate` — see `backend.tf` and
`state.tf`. Only the `noblesee-terraform-state` token can read that bucket; it
moved there from the artifacts bucket on 2026-12-05, when the app gained an R2
credential of its own. R2 speaks
the S3 API, so the stock `s3` backend drives it with the AWS-specific checks
turned off; `skip_s3_checksum` is the one you cannot omit, since Terraform
otherwise sends integrity headers R2 rejects with an opaque 400.

Locking is native (`use_lockfile`), via a conditional PUT of
`tf/terraform.tfstate.tflock`. There is no DynamoDB equivalent to arrange.

`backend.tf` is a **partial** configuration: the endpoint embeds the Cloudflare
account id and the keys are secrets, so `infra/tf` exports all three from the
values OpenBao holds as `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and
`AWS_ENDPOINT_URL_S3`. Bare `terraform` without those will fail to initialise
rather than quietly fall back to a local file.

State has held secret material — the Document AI service account key among
it, until that key was destroyed on 2026-08-19 — so any local remnant
(`terraform.tfstate.backup`) stays git-ignored.

This configuration manages the bucket holding its own state, and the two
tokens it runs with. All three carry `prevent_destroy`, so `terraform destroy`
stops at a plan error rather than deleting them. Remove resources individually
rather than destroying wholesale.

## Known drift

The site is served on `books.noblesee.com`, whose record is the tunnel CNAME
in `tunnel.tf`. The apex `noblesee.com`
and `www` redirect to `recirc.noblesee.com`. They are custom domains of the
`recirc` Worker (repo `kj`, `cloud/cloudflare/wrangler.jsonc`), which owns their
records: they are not managed here, and must not be deleted.


## OCR — no longer here

Nothing in this configuration touches OCR any more. Phase 1 runs on
**Adobe PDF Services**, whose Export PDF operation OCRs a scan and
returns a DOCX master in one call — see docs/PIPELINE.md section 8.

Adobe is not provisioned as infrastructure and never appears here. It has
no resources to create: `ADOBE_CLIENT_ID` and `ADOBE_CLIENT_SECRET` live in
OpenBao under `general/adobe`, both issued by hand from the Adobe
Developer Console, and there is nothing for Terraform to own.

### What was decommissioned

Google Document AI drove phase 1 from 2026-08-14 to 2026-08-19. On
2026-08-19 all ten of its resources were destroyed: the `OCR_PROCESSOR`,
the batch scratch bucket, the converter service account and its key, the
Document AI service agent, and four IAM bindings. `documentai.tf`,
`documentai-outputs.tf`, the `google`/`google-beta` providers and the
`infra/gc` gcloud wrapper went with them; the files are in git history.

The two APIs it enabled — `documentai.googleapis.com` and
`storage.googleapis.com` on project `gen-lang-client-0021728111` — are
still enabled. `disable_on_destroy = false` was set deliberately so that
turning an API off would be a separate decision rather than a side effect
of a destroy. Neither costs anything while unused.

One loose end outside Terraform's reach, now closed:

- The pre-move state object, `s3://noblesee/tf/terraform.tfstate`, was deleted
  on 2026-12-06. State versions written before that contained the
  service-account key as it was written. It is revoked, not redacted — which is the usual
  outcome for a credential that has ever been in Terraform state, and the
  reason state lives in the private bucket.
