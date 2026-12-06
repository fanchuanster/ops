# NobleSee

A digital preservation and e-reader accessibility project: valuable books —
traditional Chinese classics, history, and works on wisdom and living well —
rebuilt from scans into clean, reflowable editions that are genuinely pleasant
to read.

The point is not to host PDFs. The point is to make these books readable: on a
phone, on a Kindle, in the dark, at whatever type size you need.

## Stack

Next.js 16 (App Router) + React + TypeScript, with **Payload 3 embedded inside
the same application** as CMS and admin. One deployable serves the public site,
the JSON API and the editorial admin.

It runs as **one Node container on mini2**, a Mac mini at home, reached only
through a **Cloudflare Tunnel** — no port is open on the home network and no
Worker sits in front of it. The database is **Postgres** (a `noblesee` database
on the instance kj's recirc stack owns), and book artifacts live in **R2**,
reached over the S3 API with a token scoped to the one bucket. Cloudflare holds
only DNS, the tunnel, cache rules and R2, all on free plans; everything it holds
is declared by Terraform in `infra/`. Why the project left Workers, and what it
accepted in exchange — the site is down whenever mini2 is — is in
`docs/CLOUDFLARE_ARCHITECTURE.md`.

Business rules live in `apps/web/src/domain` — a framework-independent layer
that may not import Payload, Next or a database client. That boundary is
enforced by a check in `npm run verify`, not just documented.

> This replaced a WordPress implementation in August 2026. The deciding factor
> was that there were no users and no data to preserve. The old code is in git
> history — nothing was migrated.

## Running it

Development needs Node 24 and any Postgres; object storage is optional.

```bash
docker run -d --name noblesee-dev-db -p 55432:5432 \
  -e POSTGRES_PASSWORD=dev postgres:18-alpine
cd apps/web
cp .env.example .env.local     # set PAYLOAD_SECRET:  openssl rand -hex 32
npm install
npm run migrate                # apply schema to the database DATABASE_URL names
npm run seed                   # load the catalog
npm run dev                    # the site, on :3000
```

Without the `R2_*` variables, storage reports itself unconfigured: the catalog
renders, but the reader and Send-to-Kindle return 502. Point them at any
S3-compatible store to exercise delivery locally.

- Site: http://localhost:3000
- Admin: http://localhost:3000/admin — the editorial UI: review queue, library,
  collections, readers. Administrators only.
- REST: http://localhost:3000/api — Payload's API. GraphQL is disabled
  (`graphQL.disable`) and its two routes are deleted, so `/api/graphql` and the
  playground answer the REST handler's own "route not found"; REST and the
  site's own routes are the whole programmable surface. There is no
  generated admin panel; it was deleted on 2026-08-24 once `/admin` covered
  everything still needed (see `payload.config.ts`). Bootstrap the first
  administrator with `npm run create-admin`.
- API docs: http://localhost:3000/api/docs — Swagger UI over the REST API,
  generated from the collection configs (`src/plugins/apiDocs.ts`); the document
  itself is at `/api/openapi.json`. Both are administrators-only and answer 404
  to anyone else, because the document names every collection and its whole
  field shape. Authorize with a personal access token from `/account/tokens`,
  or just stay signed in — the session cookie works too.
- Health: http://localhost:3000/health — checks the database, not just the process
- Analytics: Google Analytics 4, configured by `GA_MEASUREMENT_ID` (not a
  secret — a measurement ID is served inside every page). It renders only on
  the public site and only for requests that actually arrived at
  `NEXT_PUBLIC_SERVER_URL`'s host, so development never reaches the property;
  `/admin` has its own layout and is never measured. The tag is server-rendered
  — `next/script` inside a client component puts nothing executable in the
  HTML, which is invisible to Google's own tag detector. See
  `src/lib/analytics.ts` and `components/GoogleAnalytics.tsx`.

Migrations are explicit and versioned in `apps/web/src/migrations`; the adapter
is configured with `push: false` so nothing alters the schema at boot. The
SQLite migrations from the D1 era are kept, unindexed, in
`src/migrations/sqlite-history/`; the Postgres history starts from a baseline
taken on 2026-12-05.

The seed loads the curatorial collections and two reference books (Tao Te Ching;
The Analects, in three parts, which exercises staged release). It is idempotent
— matched on slug and updated in place — and deliberately manual rather than
automatic, because updating in place would quietly revert an editor's changes.

### Deploying

The stack is `apps/web/mini2/compose.yaml`: a one-shot `migrate` (the `tools`
image, full source), then `app` (the slim standalone server), `scheduler`
(ticks the conversion pipeline once a minute) and `cloudflared` (the tunnel).
It joins kj's `recirc_default` network to reach Postgres at `postgres`, so the
recirc stack must be running first.

Once, on the machine you deploy from:

```bash
cp apps/web/mini2/.env.example apps/web/mini2/.env   # fill it in; git-ignored
```

The compose client reads `.env` locally and hands the values to mini2's
daemon, so the file lives here, never on mini2's disk and never in git. Then
build on mini2 and roll the stack:

```bash
cd apps/web/mini2
docker --context mini2 compose up -d --build
docker --context mini2 compose logs -f app scheduler cloudflared
```

`up` runs `migrate` to completion before `app` starts, so a release with a new
migration applies it first; a failed migration leaves the previous `app`
running.

### Running maintenance scripts against production

Production's database is reachable only on mini2's docker network, so the
scripts run there, in the `tools` image:

```bash
cd apps/web/mini2
docker --context mini2 compose run --rm migrate npm run release-exports
docker --context mini2 compose run --rm migrate npm run requeue-covers
```

Every script prints the database it is about to change before doing anything.

### Copying D1 into Postgres (the 2026-12 cutover)

A one-off for leaving D1, run against a **freshly migrated** database. It
reads a SQLite file loaded from a D1 export and writes through Payload's
database adapters, below hooks: ids, timestamps and every reader's password
hash survive, and no ledger entry or email fires twice.

```bash
npx wrangler@4 d1 export noblesee --remote --output d1-YYYY-MM-DD.sql
sqlite3 d1-YYYY-MM-DD.sqlite < d1-YYYY-MM-DD.sql

cd apps/web
DATABASE_URL=... D1_SQLITE_FILE=/path/d1-YYYY-MM-DD.sqlite npx payload run scripts/copy-d1-to-postgres.ts
```

It refuses a target that already has readers, then copies, resets sequences
and compares every document field by field, plus each reader's credits,
password hash and ledger total. Any difference exits non-zero with the list.
`COPY_VERIFY_ONLY=1` re-runs just the comparison, for a last check before the
DNS switch. The export holds readers' personal data: keep it out of the
repository and delete it after the rollback window.

### Creating an administrator

Payload shows its "create first user" screen only while the users table is
empty. The first reader to register closes it permanently — so on a live site
that screen is usually already gone, and there is no way back in through the
browser. Use:

```bash
cd apps/web
npm run create-admin                                              # local
docker --context mini2 compose -f mini2/compose.yaml run --rm -it migrate npm run create-admin   # production
```

It prompts for an email and a password (echo off; `ADMIN_EMAIL` and
`ADMIN_PASSWORD` work too for non-interactive use). An address that already
exists is promoted to admin rather than duplicated, and a promotion leaves the
password alone. Run it from a real terminal rather than piping input, so the
password is prompted for instead of sitting in your shell history.

## Development

```bash
cd apps/web
npm run verify        # generate types, domain-boundary check, typecheck, unit tests
npm run vibe-check    # typecheck and lint
```

A stale `src/payload-types.ts` is not a harmless staleness: it is the file
`tsc` checks every `payload.create` against, so a field removed from a
collection keeps failing the typecheck until `verify` regenerates the types.

```bash
./tools/smoke-test.sh                                # HTTP-level checks, localhost:3000
BASE_URL=https://books.noblesee.com ./tools/smoke-test.sh  # read-only against production
```

The signed-in checks register a reader and record deliveries, so they write to
whatever database `BASE_URL` names. Against a non-local host they are skipped
and reported as such — a read-only pass is a legitimate way to check a
deployment, and leaving test accounts in the live database is not. Add
`ALLOW_WRITES=1` when you do want them.

`npm run verify` covers the domain rules in isolation; the smoke test covers the
wiring between them — that the catalog only lists cleared books, that a
held-back part offers no reader link, that the DOCX master is never offered to
readers, that the page carries no download links at all, and that an anonymous
request for the EPUB stream is refused.

### Generating book artifacts

```bash
pip install python-docx ebooklib weasyprint pillow
python3 tools/generate-seed-content.py
```

Writes DOCX, EPUB and one PDF into `content/seed/`. The seed content is
generated rather than committed so it is reproducible instead of a pile of
binaries nobody can regenerate.

This used to stand in for a conversion pipeline that did not yet generate
EPUB. It no longer stands in for anything — the pipeline runs in the application
and builds real editions (docs/PIPELINE.md section 13) — but the seed is still how
the catalog gets books without uploading any.

### Preparing a downloaded scan

```bash
sudo apt install ghostscript && pip install pymupdf   # install both
python3 tools/pdf.py --dry-run *.pdf                  # what would happen
python3 tools/pdf.py 619294728-13230487-南怀瑾选集-第9卷-2013-03-P699.pdf
python3 tools/pdf.py --inspect scan.pdf                # what is in it, no changes
```

A file pulled from an archive mirror arrives with two unrelated problems, and
`tools/pdf.py` answers both in one pass at the point of intake — it is both the
engine and the one CLI; there used to be a second script, `shrink-pdf.py`, for
the size half alone, but once both were thin wrappers forwarding flags to the
same module, keeping two in sync for one job stopped earning its keep. The
filename is a database id and a byte-range suffix wrapped around the title that
actually matters, so any leading or trailing run of digits and `-` is stripped
and the file renamed in place — `南怀瑾选集-第9卷-2013-03-P.pdf`. The strip is
literal, so a trailing letter stops it: this is a filename cleanup, not a guess
at where the title really ends. The space, `.` or `_` the digits were hanging
off goes with them — `...复旦大学出版社.19.pdf` ends up as
`...复旦大学出版社.pdf`, not with the dot left dangling — and that trim runs
once rather than sending the strip round again. The scan is then measured against the same
100 MB ceiling as below and, if it is over, handed to the ladder — replacing the
file in place, so what is left is one file at one clean name rather than an
original with a smaller copy beside it. `--keep-original` leaves the input alone
and names the copy for its size instead; `--output`/`--out-dir` redirect it
elsewhere. It is then checked for whether its text layer is a text at all —
a PDF can carry tens of thousands of characters that are all one repeated code
point, rendering as page after page of blank boxes, which no amount of
shrinking fixes.

A `.txt` input gets the same rename and is held to a 1 KB floor instead of the
ladder and the glyph check — a mirror download that stopped partway is the
failure mode specific to plain text.

Renaming, shrinking and the glyph check are independent passes: `--skip-rename`
only checks the size and text layer, `--skip-shrink` only cleans the filename.
`--dry-run` reports every pass and changes nothing. `--inspect` stands apart
from both — it renames nothing and reports the ladder's rungs and the glyph
check, the way `shrink-pdf.py --inspect` used to. `--force` re-encodes even a
file already under the limit.

PyMuPDF is nominally optional and worth installing anyway: it is what trims
the ladder to the scan's own resolution and is required for the glyph check.
Without it the tool walks rungs that cannot do anything, a minute each on a
large book, and can only report which compression filters it found in the raw
bytes.

On Windows, `tools/clean-book.ps1` arranges the three things that have to be
right before any of this works — a portable Ghostscript on PATH under its
Windows name `gswin64c.exe`, a UTF-8 console so a book named
南怀瑾选集-典藏版-第05卷-扫描版.pdf prints instead of raising
`UnicodeEncodeError`, and whichever of `python`/`python3`/`py` actually runs.
It is named for the book, not the format — it takes a `.txt` source exactly
as well as a `.pdf` one, the same as `tools/pdf.py` does:

```powershell
.\tools\clean-book.ps1 $env:USERPROFILE\Downloads\619294728-南怀瑾选集-第9卷-P699.pdf
.\tools\clean-book.ps1 C:\scans\*.pdf -DryRun
.\tools\clean-book.ps1 C:\scans\book.pdf -Inspect
.\tools\clean-book.ps1 C:\scans\book.pdf -Quality 40 -Gray
```

It passes only the switches you actually gave, so the defaults stay the Python
tool's own and the two cannot drift apart; `-Help` prints them from the tool
itself. It does not change directory, so relative paths still resolve, and it
looks for the portable build in `$env:USERPROFILE\ghostscript-portable\bin`
unless `-GhostscriptDir` says otherwise. Missing Ghostscript is a warning, not
an error — renaming does not need it and most files do not need shrinking at
all. The plumbing itself is in `tools/pdf-tools.ps1`, dot-sourced by it; both
are saved with a UTF-8 byte order mark, because Windows PowerShell 5.1 reads a
`.ps1` as ANSI without one and turns the Chinese in them into mojibake.

The upload limit is 100 MB, and it is not a number we chose: it is Adobe's
ceiling for the Export PDF call and Cloudflare's request cap on this plan
(docs/ARCHITECTURE.md and docs/STORAGE.md). A 400-page book scanned at 300dpi goes past it
easily, and those are the books this library is for.

The shrink ladder re-encodes the page images at a lower resolution and changes
nothing else — no pages dropped, no splitting, text and vectors carried
through as text and vectors. It descends the ladder and stops at the first
rung under the limit, so the result is the best quality that fits rather
than the smallest file it could make.

The ladder stops at 200 dpi, because below that Adobe starts losing dense
traditional Chinese glyphs and the book arrives as a master full of noise —
a document transaction and a proofreader's afternoon spent on something worse
than nothing. `--min-dpi` goes lower and says so on the way past.

**Resolution is not always the lever.** A rung above the scan's own resolution
downsamples nothing, and a scan already compressed hard re-encodes to the size
it started at — so a 225 MB book can come back the same size at every rung. The
tool measures that rather than assuming it: each rung is judged against the rung
above it rather than against the input, so the re-encoding every pass does is
never read as a downsample; nothing is extrapolated from a rung that did not
earn it; and a scan already under the whole ladder — a 150 dpi book under the
200 dpi floor — is given one pass instead of four identical ones, with the
reason on the line. When resolution cannot help, the tool says so and names
what can.
`--quality` recompresses the images even when nothing downsamples, and `--gray`
is the bigger win for a black-and-white book photographed in colour, though it
takes the red seals with it.

The result is named for the size it came out at — `scan-28MB.pdf` — which is
the one fact you wanted when the whole point was getting under a number.
`--output`/`-o` overrides it.

`--quality` is a 0-100 scale over Ghostscript's `QFactor`, defaulting to 60,
which is Ghostscript's own default. It is deliberately not `-dJPEGQ`: that
switch belongs to the jpeg output device and `pdfwrite` ignores it, so every
value of it produced byte-identical output and the flag was a placebo.

It reads the limit out of `domain/publication.ts` rather than keeping its own
copy, which has already moved once (64 MB until 2026-08-24).

Keep the original. NobleSee preserves the file it is given — the upload *is*
the book's PDF artifact and what a reader is sent — so shrinking is how a book
gets in, not an archival step.

## Layout


```
apps/web/                    the application — public site, API and admin
  src/domain/                business rules; imports no framework (enforced)
  src/collections/           Payload collections: Users, Media, Books, Parts, Collections
  src/lib/                   Payload-aware query helpers for the site
  src/app/(frontend)/        public pages
  src/app/(payload)/         admin and API routes
  src/migrations/            versioned schema migrations
  src/seed/                  catalog seed
  scripts/create-admin.ts    bootstraps an admin once the first-user screen is gone
  Dockerfile                 `runner` (standalone server) and `tools` (migrations, scripts)
  mini2/                     the production compose stack, its scheduler and .env template
  src/lib/conversion/        the pipeline: DOCX, EPUB, the LLM client, the runner
content/seed/                generated book artifacts (DOCX/EPUB/PDF)
infra/                       Terraform: R2, DNS, the tunnel, cache rules
tools/                       smoke test, seed-content generator, R2 mirror, PDF shrinker
docs/                        architecture decisions and roadmap
```

## Send to Kindle

A reader adds their `@kindle.com` address on `/account`, and each part gains a
**Send to Kindle** button. Delivery is authorized by exactly the same code path
as a download — rights, staged release and the per-reader limit — and recorded
in the same ledger, because it *is* a download that happens to arrive by email.
Taking the EPUB and also sending it to a Kindle is still one book against the
limit.

Two things must be true before anything arrives:

1. **The reader has added `kindle@noblesee.com`** to their Approved Personal
   Document E-mail List, under *Manage Your Content and Devices → Preferences →
   Personal Document Settings* in Amazon. The account page walks them through
   it, deliberately prominently: Amazon **silently discards** documents from an
   unapproved sender — no bounce, no error, the book simply never appears — so
   this is the one failure the UI has to prevent rather than report.
2. **The sending domain is verified.** Delivery goes over Resend's HTTP API.
   Set `RESEND_API_KEY` in `apps/web/mini2/.env`, and put
   the SPF/DKIM records Resend issues into `email_dns_records` in
   `infra/terraform.tfvars`. Amazon drops mail failing either check, just as
   silently.

With `RESEND_API_KEY` unset the feature switches itself off rather than
offering a button that cannot work.

The sender address lives in `src/domain/kindle.ts` as one constant, so the
reminder shown to readers and the `From:` header cannot drift apart.

## Domain rules worth knowing

**Rights fail closed.** Every book carries an explicit rights status; only
`public_domain`, `licensed` and `permission_granted` may be distributed
publicly. `unknown` is deliberately not distributable — an unreviewed book is
never published by default. A Part may be *more* restricted than its Book, never
less.

**There are no downloads.** A book is read here, in the reflowable reader, or
sent to the reader's device. It is never handed over as a file to collect. That
is a product decision, not a technical limit: NobleSee exists to make books
pleasant to *read*, and a folder of PDFs is not that.

**Delivery limits count books, not files.** A reader who sends both the EPUB
and the PDF of one book to their Kindle has consumed one slot, because they
read one book. Reading in the browser is never limited at all — the policy
paces bulk delivery, and charging someone for opening a book would penalise
exactly the behaviour the site is for. This is an application-level fairness
policy, not a bandwidth control.

**Staged release is a per-reader clock.** Part N+1 opens a fixed delay after
*that reader* reached part N — so someone who discovers a book a year late gets
the same paced experience as an early reader. It is a reading rhythm, not
scarcity: nothing expires, and starting late costs nothing.

All three are enforced server-side. The frontend renders what the API permits
and is never the only thing between a reader and a restricted file.
