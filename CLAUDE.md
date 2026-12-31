# NobleSee — Architecture & Implementation

You are the lead architect and implementation engineer for **NobleSee**.
Inspect the repository before assuming anything. Keep the architecture
production-oriented without unnecessary complexity. Prefer mature
open-source components and hosted APIs over reinventing. Flag
requirements that are technically, legally or operationally problematic
rather than implementing them blindly, and propose an alternative.

**These documents hold what the code cannot say**: why a decision went
the way it did, what was tried and rejected, and which rules must not be
broken. Anything discoverable by reading the code belongs in the code.
When you change a decision, change the file that owns it.

---

# MISSION

Valuable books — traditional Chinese classics, historical works,
cultural and philosophical texts — exist online only as scanned PDFs,
which are painful to read on modern devices.

    find valuable books with poor e-reader accessibility → OCR them →
    reconstruct and proofread → produce high-quality EPUB editions →
    make them genuinely pleasant to READ.

The goal is not to host PDFs. Reading should feel like a good Kindle
book: clean typography, reflowable text, adjustable size, chapter
navigation, low distraction, faithful to the original's meaning.

The project promotes reading, learning, wisdom, healthy living and
constructive use of time. Express this positively. Do **not** design the
platform around explicit content or let it become a catalog for it; the
anti-explicit-content initiative is secondary to the book mission.

# BUSINESS MODEL

Mission first, with revenue to fund digitization, proofreading and
hosting: e-reader affiliate sales, small paid unlocks, donations. No
dark patterns — a reader should never feel the project's purpose is to
sell them something.

# 1. PROJECT

**NobleSee**, at **books.noblesee.com** (the apex noblesee.com redirects to recirc.noblesee.com): online reading, AI-assisted
digitization, EPUB/PDF editions, paid unlocks, donations,
Send-to-Kindle, a credit economy, user blogs, affiliate sales, a
conversion portal for readers' own material, and reading levels.

**There are no book downloads.** A book is read here, in the reflowable
reader, or sent to the reader's device — never handed over as a file to
collect, because a folder of PDFs is not the reading experience this
project exists to provide. "Download" survives in the code as the name
of the *authorization* concept, the rights-and-credit decision. Kindle
delivery runs through exactly that path, being a download that arrives
by email.

---

# 2. IMPLEMENTATION PRINCIPLES

## 2.1 Next.js + Payload is the platform

**Next.js + React + TypeScript with Payload CMS on Postgres.**
Payload runs *inside* the Next application, so admin, API and public
site are one deployable: a **Docker container on mini2**, the home
server, behind a Cloudflare Tunnel. The database is a `noblesee`
database in the Postgres instance that kj owns on mini2; objects live in
**R2**, reached over the S3 API with a key scoped to one bucket.

Migrations are explicit and versioned, and the adapter runs with `push`
off. **Nothing may alter the schema at boot.**

**Payload's generated admin panel is not used.** `/admin` is NobleSee's
own editorial UI and the only one. The cost is real and worth stating:
the ledger collections have no browsing screen for anyone but their
owner, reachable only through the API. Building those screens is fair to
want; it is not a reason to bring back a second admin.

**The API is REST, and only REST.** GraphQL is disabled and its routes
deleted. Nothing called it — the site is server components and server
actions over Payload's local API — and it cost a second access-control
surface to get right plus a schema built at boot. The OpenAPI document is generated from the
collection configs so it cannot drift, and is administrators-only
because it maps every collection and field.

**Business logic belongs in the domain layer**, never in UI components
and never buried in Payload hooks. That layer must not import Payload,
Next or a database client — Payload calls into it, never the reverse.
`npm run verify` enforces this.

These stay server-side, never in the browser: book management, release
scheduling, delivery authorization and credit accounting, payment state,
rights enforcement, conversion orchestration, Kindle delivery, and all
AI and API integrations.

**Do not put long computation in the app.** mini2 is an 8 GB machine
shared with kj's stack, and the site goes down when it does. Anything
wanting an OCR model or a GPU belongs behind an HTTP call — as Adobe PDF
Services and xAI already are. I/O-shaped request handling and light
work such as EPUB assembly belong in the app; heavy computation does
not.

## 2.2 Open source and third-party integration are welcome

Where a mature library, model or hosted API does the job, use it. The
default answer to "should we build this ourselves?" is no.

Conditions: honour licences and keep attribution; keep the dependency
behind a replaceable interface; credentials from the environment, never
source; and when user-owned content goes to a third party, say so on the
screen where that is chosen. The rule is disclosure and a private
alternative, not prohibition.

## 2.3 Coding standards

House rules, shared with this author's other repositories and imported
rather than restated so the copies cannot drift.

@mds/MSM_Automations/CLAUDE-coding.md

What they mean here:

- **Never bare `console.*`** — the project has a logger: `logError` and
  `logWarn` in `lib/logError.ts`.
- **Reuse means the domain layer for rules and the lib layer for I/O.**
  Look there before adding a function.
- **Rules are pure functions.** Test the case, name the test after it.
- **Machine-read directives survive the no-comments rule**: `@ts-*`,
  `eslint-*`, `/// <reference>`, `# shellcheck`, `# noqa`.

Python- or MSM-specific rules belong in the Python house file, not the
imported core.

**`npm run vibe-check` is the linter** — `tsc --noEmit && eslint .`, a
flat config over typescript-eslint's recommended set and Next's
core-web-vitals. It makes the logger rule machine-enforced rather than
remembered, and what it deliberately does *not* say is the part worth
recording:

- **`no-console` is off in `scripts/**` and `src/seed/**`**, whose
  printed output *is* their interface, and in `lib/logError.ts`, which
  is the logger itself. Everywhere else a bare `console.*` fails.
- **`no-img-element` and `no-html-link-for-pages` are off.** Both are
  deliberate here: covers stream through the app's own route rather than
  an image optimizer (STORAGE.md 14), and a plain `<a>` is how the site
  navigates without shipping a router to the browser (FRONTEND.md).
- **Unused arguments are not checked in `src/migrations/**`**, where
  `{ db, payload, req }` is the signature `payload migrate:create`
  writes, not something a person chose.

Three findings are left as **warnings rather than silenced**, because
they are real and fixing them changes runtime behaviour: `Date.now()`
during render in `ConversionProgress`, a synchronous `setState` in an
effect in `Reader`, and `window.location.assign` in `UploadForm`.

## 2.4 Working in this repo

- **Branches.** `main` is default, `wen_dev` is the working branch.
  Every change reaches `main` through a pull request from `wen_dev`,
  never a local merge. `.github/workflows/pr-pipeline.yml`, the same
  pipeline as kj, tax and uberx, reviews each push, fixes what it can,
  runs the checks and merges. It stops with a `needs-human` label when a
  finding needs the owner. The merge deletes `wen_dev` on GitHub, by
  design: after it, `bash .reset.sh` recreates `wen_dev` off the fresh
  `main`.
- **Nothing enters Cloudflare except through Terraform.** `infra/` is
  the record; a hand-made resource is in no state file and no diff. Use
  the CLI and dashboard to read.
- **Verify the assumption, especially in a hurry.** "It can't do X" and
  "my change can't have caused this" are hypotheses until a command
  proves them.
- **To drive the live site programmatically, use
  `FANCHUANSTER_ACCESS_TOKEN` from OpenBao** — the
  maintainer's administrator token, handed to a command by
  `others/openbao/with-env.sh . <command>`. The value
  never belongs in source, a commit, a log line or a bug report. It is a
  live credential on the production catalog: read freely, write
  deliberately. `docs/API.md` has the header format.

---

# 3. ARCHITECTURE

One app container on mini2 serves the public site, the API, the
editorial UI **and the conversion pipeline**, over Postgres and R2,
calling out to Adobe PDF Services, xAI and Resend. A scheduler container
calls the tick endpoint once a minute to advance one book. cloudflared
dials out from mini2, so no home port is open.

**Availability follows mini2, by decision.** When mini2 or its network
is down, readers get Cloudflare's error page; there is no fallback.
That bought a zero Cloudflare bill and no bundle or CPU limits. The
Postgres data is protected by kj's backups: WAL shipped to R2 every 30
seconds, weekly base backups, three weeks kept.

The dividing line for what runs here is CPU shape, not importance:
I/O-shaped work runs in the app, work that needs a model goes behind an
HTTP call. Kindle delivery goes over Resend's HTTP API.

Deployment is `docker --context mini2 compose up -d --build` from
`apps/web/mini2/`, and Terraform for everything Cloudflare holds.
Kubernetes remains a possible future target — do not introduce
Kubernetes-specific complexity into the MVP.

---

# THE REST OF THE SPECIFICATION

This file holds what applies everywhere. The rest lives beside it in
`docs/`, keeping the original section numbers so a cross-reference like
"(5.2)" still finds its home. **Read the file covering the area you are
about to change** — each states rules that are not derivable from the
code.

| File | Sections | Read it before |
|---|---|---|
| `docs/ARCHITECTURE.md` | 3 | OCR, the phases, sources, queueing |
| `docs/PIPELINE.md` | 4, 7–13 | conversion, correction, formats, the cron |
| `docs/BOOKS.md` | 5, 5.1, 5.3, 5.4 | the book model, covers, levels, shelves |
| `docs/CREDITS.md` | 5.2 | anything that moves a balance or prices a book |
| `docs/RIGHTS.md` | 6, 6.1, 6.2 | publication, moderation, the upload portal |
| `docs/STORAGE.md` | 14 | object keys and naming |
| `docs/FRONTEND.md` | — | the public site and the reader |
| `docs/API.md` | — | driving the site from outside a browser |

Also `docs/CLOUDFLARE_ARCHITECTURE.md` for what runs where and why, and
`docs/ROADMAP.md` for what is actually built.
