# NobleSee infrastructure

Terraform for the Cloudflare resources the site runs on: the R2 artifact
bucket, DNS, the tunnel that serves the site from mini2, its cache rules and
the application's bucket-scoped R2 token. Until the move to mini2 is torn
down (openspec change `move-books-to-mini2`) it also still holds the D1
database and the Worker's attachment to the domain, kept as the rollback
target.

## What Terraform does and does not own

Terraform owns **infrastructure**. It does not own the **Worker script** —
that is built by OpenNext and shipped by `wrangler`.

The split is deliberate. Putting the compiled bundle in
`cloudflare_workers_script` would make every `wrangler deploy` show up as
drift on the next `terraform plan`, with Terraform trying to roll the code
back to whatever it last saw. Splitting on the code/infra line stops the two
tools fighting over one resource.

## Credentials

Terraform runs with three credentials from the repo-root `.env`, and issues two
of them itself (`tokens.tf`):

| `.env` name | What it is | Made by |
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

**D1 only appears if the token is scoped to one specific account.** With
*Account Resources* set to "All accounts", the permission dropdown does not
offer D1 at all — it is not hidden behind a search term or a plan, it is simply
absent from the list. Scope the token to the single NobleSee account and it
appears. This cost an afternoon: the failure looks like a missing permission
that cannot be granted, when it is really a scope that suppresses the option.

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
set -a; . ./.env; set +a
ACC=<account-id>; ZONE=<zone-id>
for p in "accounts/$ACC/r2/buckets" "accounts/$ACC/d1/database" \
         "accounts/$ACC/workers/scripts" "zones/$ZONE/rulesets" \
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
# CLOUDFLARE_API_TOKEN in .env, scoped as above

./tf init
./tf plan
./tf apply
```

`infra/tf` is a thin wrapper around `terraform` — same subcommands and flags.
It loads `.env` and fails with a usable message when the token is missing;
the provider's own error in that case is an unexplained authentication
failure. Bare `terraform -chdir=infra` works too if you export the token
yourself.

### Serving from mini2

The tunnel, its ingress and the app's R2 token exist from the first apply;
whether the public hostname points at them is a switch. Copy the outputs into
`apps/web/mini2/.env` on the machine you deploy from:

```bash
./infra/tf output -raw tunnel_token       # TUNNEL_TOKEN
./infra/tf output -json app_r2_env        # the four R2_* lines
```

To rehearse before cutover, route a spare hostname to mini2 and set
`NEXT_PUBLIC_SERVER_URL` to it while rehearsing:

```bash
./infra/tf apply -var rehearsal_hostname=mini2-books.noblesee.com
```

The cutover is **two applies, never one**. The Worker's custom domain and the
tunnel's CNAME claim the same hostname, and Terraform does not order the
destroy of one resource before the create of an unrelated other, so a single
apply can fail on a record that already exists. A validation refuses
`serve_from_mini2 = true` while `worker_deployed` is still true:

```bash
./infra/tf apply -var worker_deployed=false                          # Worker detached; site down
./infra/tf apply -var worker_deployed=false -var serve_from_mini2=true   # tunnel CNAME; site back
```

Record both values in `terraform.tfvars` afterwards. Rolling back is the same
two steps in reverse.

`worker_deployed` also drives the Worker's cron and its workers.dev address
(`worker.tf`), so the first apply silences the old Worker completely and a
rollback brings all three back. Done on 2026-12-06 between 02:02:55 and
02:04:42 UTC; the final D1 export is `noblesee/backups/d1/d1-final-20261206T0203Z.sql`.

The app's R2 token is scoped to the artifacts bucket. Terraform state lives in
a separate bucket (see State), so the application cannot read it.

Cache rules cache only `/_next/static/*`, whose names carry a content hash,
and bypass everything else. Pages and covers are answered per viewer and must
never be cached by URL.

### Ordering: the Worker must exist before the domain attaches to it

A custom domain cannot point at a Worker that has not been deployed, so the
first run is three steps:

```bash
./infra/tf apply                                 # 1. bucket, D1, DNS
cd apps/web && npx wrangler deploy               # 2. the Worker itself
./infra/tf apply -var worker_deployed=true       # 3. attach the domain
```

Set `worker_deployed = true` in `terraform.tfvars` afterwards; it is only
false for the initial bootstrap.

Wire the Worker's bindings from Terraform rather than by hand:

```bash
./infra/tf output -json wrangler_bindings
```

## Decisions worth knowing

**D1, not Hyperdrive.** Hyperdrive is a connection *pooler* — it still needs a
PostgreSQL server reachable from the public internet, which would mean adding a
database vendor alongside Cloudflare. That is the opposite of what
"Cloudflare-native" is for. D1 is Cloudflare's own database and Payload has a
SQLite adapter. The cost, paid once: the schema migrations were written for
PostgreSQL and have to be regenerated for SQLite.

**The bucket is private, and stays that way.** There is no public-access
resource in `r2.tf` on purpose. Every artifact is reached through a short-lived
signed URL or streamed by the Worker after a server-side authorization
decision. A public bucket would defeat the rights, staged-release and
download-limit rules in one step.

**CORS is scoped to the site's origin, not `*`.** These objects are
access-controlled; a wildcard would let any page on the internet read a signed
URL's response if it ever obtained one.

**Lifecycle rules sweep `conversion/` only.** Anything under `books/` is the
product of OCR, proofreading and human review — the expensive part of this
project — and must never be aged out by a storage rule.

**Read replication is disabled on D1.** Payload reads and writes on the same
request path (sessions, the download ledger). An eventually-consistent replica
would let a reader's own download briefly vanish from their history and, worse,
let the download limit under-count.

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
repo's `.env` as `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and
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

The site is served on `books.noblesee.com`, whose record
`cloudflare_workers_custom_domain` creates and owns. The apex `noblesee.com`
and `www` deliberately point nowhere; if a hand-made apex record (such as the
old Cloudflare Tunnel CNAME) is still in the zone, delete it in the dashboard —
it is not managed here.


## OCR — no longer here

Nothing in this configuration touches OCR any more. Phase 1 runs on
**Adobe PDF Services**, whose Export PDF operation OCRs a scan and
returns a DOCX master in one call — see docs/PIPELINE.md section 8.

Adobe is not provisioned as infrastructure and never appears here. It has
no resources to create: the Worker holds `ADOBE_CLIENT_ID` and
`ADOBE_CLIENT_SECRET` as secrets, both issued by hand from the Adobe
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

Two loose ends outside Terraform's reach:

- The Worker still carries a `GOOGLE_SERVICE_ACCOUNT_KEY` secret. The key
  it holds was deleted at Google and authenticates nothing, so this is
  tidiness rather than exposure. Removing it redeploys the Worker:

  ```bash
  cd apps/web && ./cf npx wrangler secret delete GOOGLE_SERVICE_ACCOUNT_KEY
  ```

- The pre-move state object, `s3://noblesee/tf/terraform.tfstate`, still sits
  in the artifacts bucket, where the app's token can read it, until it is
  deleted by hand. It and older state versions contain the service-account
  key as it was written. It is revoked, not redacted — which is the usual
  outcome for a credential that has ever been in Terraform state, and the
  reason state lives in the private bucket.
