# Cloudflare architecture: what runs where

Since 2026-12-06 NobleSee runs **no code on Cloudflare**. The app, its
database and its conversion scheduler run on mini2; Cloudflare is the front
door and the object store. This file records what Cloudflare still does, and
why the project spent four months on Workers and then left.

## What Cloudflare holds now

All of it is declared in `infra/` (Terraform, never the dashboard).

| Piece | Role |
| --- | --- |
| DNS for noblesee.com | `books.` is a proxied CNAME to the tunnel; mail records for Send-to-Kindle |
| Tunnel `noblesee-mini2` | cloudflared on mini2 dials out to it; no home port is open |
| Cache rules | `/_next/static/*` cached at the edge; everything else bypassed, because pages and covers answer per viewer |
| R2 `noblesee` | books, covers, editions, conversion scratch; reached over the S3 API |
| R2 `noblesee-tfstate` | Terraform state, readable only by its own key |
| Email routing | `tax@` forwarding |

The Postgres backups live in kj's `recirc-backups` bucket, managed from kj.

All of this is on Cloudflare's free plan. Workers Paid was cancelled on
2026-12-06.

## The dividing line, which still holds

The question is not "is this important" but **"what shape is this work?"**
I/O-shaped work (render a page, check access, stream an object, call an
upstream API and wait) runs in the app. Work that needs a model (OCR, LLM
correction) goes behind an HTTP call: Adobe PDF Services, xAI. Zip-and-XML
work such as building a DOCX master or an EPUB is light and runs in the app.

That test was first written for Workers, where CPU time was the bill and the
limit. It survived the move because mini2 is a small shared machine: 8 GB,
alongside kj's stack.

## The Workers era, 2026-08-12 to 2026-12-06

The app ran as one Cloudflare Worker, built by OpenNext, over D1 and R2
bindings. What it taught, kept because the reasons are not in the code:

- **Bindings replace credentials.** No connection string and no S3 key
  existed anywhere. Leaving Workers brought both back; they are kept as
  narrow as Terraform can scope them (`infra/tokens.tf`, `docs/STORAGE.md`).
- **Payload's admin made the bundle.** Payload core was bundled once per
  runtime entry point, about 6 MB gzipped in all. That fits Workers Paid's 10 MB
  but not the 3 MB free tier. Fitting free meant dropping both `/admin` and the
  REST API, and that was rejected.
- **D1 capped a query at 100 bound parameters.** A list of ids in one `in`
  broke the admin library at the 50th book. `MAX_IN_VALUES` batching came
  from this. Postgres has no such limit, so the batching is now caution, not
  necessity.
- **No native code.** `sharp` could not run, so uploaded covers are stored
  at the size they arrive. drizzle-kit had to be stubbed out of the bundle.
  Both constraints are gone. Cover resizing is possible again but not built.
- **A queue was planned and never built.** The book row is the durable
  record of a conversion, so its own state is the queue and a once-a-minute
  tick advances it. That design moved to mini2 unchanged; a scheduler
  container calls the same endpoint (`docs/PIPELINE.md`).

## Why it ended

The bill and the ceiling. Workers Paid cost $5 a month to fit a bundle that
kept growing with every feature, under a 10 MB cap and a per-request CPU
limit. mini2 was already running Postgres for kj, with backups to R2.

The price is availability: **the site is down whenever mini2 is.** That
was weighed and accepted (openspec change `move-books-to-mini2`). A branded
outage page was also dropped, because Cloudflare custom error pages are a
paid feature. Readers see Cloudflare's own 1033 page instead.

The cutover took two minutes of downtime. All 351 documents were copied from
D1 and verified field by field, password hashes included. D1 and the Worker
were deleted the same day. The final D1 export is
`noblesee/backups/d1/d1-final-20261206T0203Z.sql`.
