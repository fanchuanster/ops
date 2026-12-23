# Prompt: move a project's credentials to OpenBao

Open Claude Code in the project (`~/ws/tax`, `~/ws/kj`, ...) and paste everything below the line.

---

Move this project's credentials from env files to OpenBao. Each program gets its credentials in
memory as it starts, and in the end no `.env` stays on disk. OpenBao runs on mini2 and its tools are
ready in `~/ws/ops/others/openbao`. Read its `README.md` first. `~/ws/ops` was moved the same way: use
its `.env.template`, `apps/web/mini2/.env.template`, `apps/web/mini2/compose.yaml` and `infra/tf` as
examples. Don't change anything in `~/ws/ops`.

## Tools

| Command in `~/ws/ops/others/openbao` | Use |
|---|---|
| `login.sh` | The owner runs it in their own terminal; lasts 12 hours |
| `with-env.sh <folder> <command...>` | Runs a command with the values that `<folder>/.env.template` names; writes no file, and doesn't start if an entry is missing |
| `check-env.sh <folder>` | Lists the names that differ between the template and the old `.env`, never values |
| `put-secret.sh <section/entry> <env-file> FIELD[=NAME_IN_FILE]...` | Stores values, keeps the entry's other fields and reads each back; refuses to change a value without `--replace` |
| `where-used.sh <section/entry>` | Lists the templates that use an entry |

If a tool says you are not signed in, ask the owner to run `login.sh`. Never ask for the password or
the root token.

## Where a credential lives

- `general/<service>`: keys to accounts with public services, and anything two projects share. Every
  project can read it.
- `<project>/<entry>`: what works only for this project.

Current values are already stored. Existing `general` fields:

- `cloudflare`: `CLOUDFLARE_TOKEN_ADMIN_API_TOKEN`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_ENDPOINT`, `ACCOUNT_ID`
- `gemini`: `GEMINI_API_KEY`, `GEMINI_API_KEY_FALLBACK`; `xai`: `XAI_API_KEY`
- `resend`: `RESEND_API_KEY`, `RESEND_ADMIN_KEY`; `telnyx`: `TELNYX_API_KEY`; `stripe`: `STRIPE_SECRET_KEY`
- `google`: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GMAIL_APP_PASSWORD`; `youtube`: `YOUTUBE_REFRESH_TOKEN`
- `nowpayments`: `NOWPAYMENTS_API_KEY`, `NOWPAYMENTS_IPN_SECRET`; `snaptrade`: `SNAPTRADE_CLIENT_ID`, `SNAPTRADE_CONSUMER_KEY`
- `crypto-com`: `LAB_API_KEY`, `LAB_API_SECRET`, `DASHBOARD_API_KEY`, `DASHBOARD_API_SECRET`
- `massive`, `eodhd`, `docuseal`, `adobe`, `jira`, `x`: the names those services' variables already have

## Rules

- Never print a value, in output, a diff, a log or a commit. Show names, or compare hashes.
- Work on this project's working branch. Don't commit, push, open a pull request or deploy unless told.
- Ask before deleting or overwriting any existing env file, naming what in it is not in OpenBao.
- No credential goes in a template. Plain settings such as URLs may; in a public repo, personal data
  such as an email address may not.
- Follow this repo's `CLAUDE.md`, including its rules on comments and attribution.

## Steps

1. **List every reader.** Find each env file by name, and everything that reads it: `--env-file`,
   `env_file`, `source`, `grep`/`sed`, dotenv, framework loading, skills, docs, scheduled jobs, and
   other repos in `~/ws`. Show the list before changing anything.
2. **Write `.env.template`** beside each `.env`, one line per variable that something reads:
   `NAME=plain value` or `NAME=bao:section/entry#FIELD`. The field may differ from the name. Leave
   out variables nothing reads, and list them.
3. **Run `check-env.sh <folder>`** until the only differences are the ones you listed. Store what is
   missing with `put-secret.sh`.
4. **Switch each reader.** A script can restart itself through `with-env.sh` when its variables are
   absent, as `~/ws/ops/infra/tf` does. In Compose, name every variable under `environment:` instead
   of `env_file`, with `${NAME:?}` for each required one, so a deploy without `with-env.sh` stops.
   Pass a container only what it uses.
5. **Verify without deploying.** Compare, by hash per name, the environment from
   `with-env.sh <folder> docker compose -f ... config --format json` with that of the running
   container (`docker --context mini2 inspect`). In the config output `$$` means `$`. Move the old
   `.env` out of use only for this test if the owner agrees; otherwise note that Compose and
   frameworks may still be reading it. Run the project's own tests.
6. **Update the docs** that say to fill in or read `.env`.
7. **Report** what changed, what differs and why, and which old env files are ready to delete. Ask
   before deleting them.

## Traps

- Scripts that `grep` or `cut` a value out of `.env` need the variable instead.
- `docker compose logs`, `ps`, `stop` and `run` also stop on a missing `${NAME:?}`. Run them through
  `with-env.sh`, or use `docker --context mini2 logs <container>`.
- `docker run --env-file` becomes one `-e NAME` per variable, which takes the value from the
  environment. Never write `-e NAME=value`: other processes can see it.
- Containers keep the environment they were created with, so they restart without OpenBao.
  Recreating one needs a sign-in.
- zsh doesn't split `$VAR` into words: use a function or an array for a command prefix.
- Vite reads `.env.local` over `.env`, even in production builds, and `.env.production` over both.
- Multi-line files such as JSON keys are stored base64-encoded and decoded where they are used.
- **Unattended jobs** (launchd, cron, restarts by a script) outlive the 12-hour sign-in. Don't invent
  a login or save one anywhere: list those jobs, leave them working as they are, and ask the owner.

## If this is tax

Fields: `tax/portal` has `PAYLOAD_SECRET`, `SIN_KEY`, `DOCUMENT_KEY`, `TOTP_KEY`, `CONTACT_KEY`,
`CRON_SECRET`, `NEXT_SERVER_ACTIONS_ENCRYPTION_KEY`, `STRIPE_WEBHOOK_SECRET`, `TUNNEL_TOKEN`,
`TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`
(tax's own client, not the one in `general/google`), `BACKUP_R2_ACCESS_KEY_ID`,
`BACKUP_R2_SECRET_ACCESS_KEY` and `BACKUP_AGE_RECIPIENT`. `tax/portal-dev` has the local
`PAYLOAD_SECRET`, `SIN_KEY`, `DOCUMENT_KEY`, `TOTP_KEY` and `CRON_SECRET`. `tax/efile` has `EFILE`.

- `mini2/compose.yaml` already names its variables. Those written `${NAME:-}` go empty silently, so
  put all of them in the template.
- `deploy.sh` checks that `mini2/.env` exists, links it into its deploy tree, passes it with
  `--env-file` and reads `CRON_SECRET` from it with `grep`. The build also needs
  `NEXT_SERVER_ACTIONS_ENCRYPTION_KEY`. Test with `--dry-run`.
- `infra/tf` sources the root `.env`: its `CLOUDFLARE_API_TOKEN` is
  `general/cloudflare#CLOUDFLARE_TOKEN_ADMIN_API_TOKEN`, and its `CLOUDFLARE_S3_*` are the `R2_*`
  fields there. `infra/tf-mini2.sh` copies a temporary `.env` to mini2, which breaks the no-file
  goal: propose a way to pass the values without a file. Verify with `plan`, never `apply`.
- `mini2/README.md` has about ten `--env-file mini2/.env` commands to update.
- Portal development reads `portal/.env`; its dummy Stripe and DocuSeal values stay plain.
- Leave out: moving the Terraform state (a separate change), `cra/.env` (personal data) and the CRA
  sign-in (it has its own keychain).

## If this is kj

Fields: `kj/console` has `POSTGRES_PASSWORD`, `JWT_SECRET`, `COOKIE_SECRET`, `CHANNEL_KEY`,
`ADMIN_EMAIL`, `ADMIN_PASSWORD` and `TUNNEL_TOKEN`. `kj/console-dev` has `JWT_SECRET`,
`COOKIE_SECRET`, `DEV_DATABASE_URL`, `DEV_ADMIN_EMAIL` and `DEV_ADMIN_PASSWORD`. `kj/workers` has
`MEDUSA_SECRET_KEY` and the marketplace and Facebook logins under their current names. `kj/cro` has
`ADMIN_TOKEN`.

- `cloud/mini2/compose.yaml` uses R2 for both the app and the backup: both are the `R2_*` fields of
  `general/cloudflare`. Several variables are written `${NAME}` without `:?` and go empty silently.
- `sync/worker.sh` starts the workers on mini2 and this Mac with `docker run --env-file .env`, read on
  this Mac, and checks `FB_USER2` with `grep`. The workers use many plain settings from the root
  `.env` too, so the template must carry those.
- Channel passwords set in the console win over the `.env` ones: keep that order.
- `CHANNEL_KEY` must never change, or every saved password becomes unreadable. Its steps in
  `cloud/mini2/README.md` copy it into `.env`: replace that part.
- `cloud/mini2/README.md` also says to put NobleSee's `DATABASE_URL` into an ops `.env`. That file is gone:
  it is stored as `noblesee/web#DATABASE_URL`.
- `CLAUDE-cloudflare.md` and some skills read values out of `.env` with `grep`.
- `cloud/console` loads its own `.env` through Medusa's `loadEnv`; check that the environment wins.
- The storefront's publishable key is public, so it needs no OpenBao entry. Put it in a committed
  `cloud/storefront/.env` (the root `.gitignore` needs an exception), and move `.env.local` to
  `.env.development.local`. Check that the production build holds the live key.
- Don't open `cloud/cloudflare/.prod-secrets.env` or any `.env.production` without the owner's
  explicit approval.

## If this is another project

`agent-vault/access`, `agent-vault/dashboard` and the `general` market data entries exist for
agent-vault, whose scheduled jobs fall under the unattended rule. uberx has no env file; its GitHub
Actions secrets stay in GitHub, with OpenBao as the master copy. For a new project, the owner first
runs `add-project.sh <name>` with the root token.
