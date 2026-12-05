*Part of the NobleSee specification. `CLAUDE.md` is the entry point;
this file is object storage. It records decisions, not structure.*

# 14. STORAGE

Production is **Cloudflare R2**, chosen because the domain and DNS
already live on Cloudflare and R2 has no egress fees. Since the
application moved off Workers to mini2 (2026-12), it reaches R2 over the
**S3 API**, the binding being a Workers-only door. That brings back the
credential the binding had made unnecessary, so it is kept as narrow as
it can be: one R2 API token, scoped to the one bucket, issued by
Terraform, living only in the mini2 `.env` as `R2_ACCESS_KEY_ID` and
`R2_SECRET_ACCESS_KEY` beside `R2_ENDPOINT` and `R2_BUCKET`. With those
unset, object storage reports itself unconfigured rather than failing
at boot. Path-style addressing is forced so the same client works
against any S3-compatible stand-in in development. **No key changed in
the move** — the layout below is what the binding wrote and what the S3
client reads.

**Artifacts stream through the application. Never redirect to a public
object URL** — protected artifacts must not be reachable without passing
the server-side rights and credit checks. The S3 API could now presign a
URL; it is deliberately not used for artifacts, because a presigned URL
outlives the authorization decision that produced it and can be handed
on. Revisiting that for bandwidth reasons is a separate decision.

## Naming

**A book is a folder named after its id, and every object it owns lives
in it.** The filename says what the file *is*, because the folder
already says which book it belongs to:

    books/{id}/
      book.pdf           the upload, kept as uploaded
      master.docx        the master
      book.epub          the reading edition
      book.txt           a text upload, kept as itself
      cover.jpg          the cover
      cover-2.jpg        the other rendered candidates, written by the
      cover-3.jpg        browser (POST /covers/{id})
      suggestions.json   what the model proposed
      decisions.json     the same file with `approved` filled in

    covers/{filename}    an uploaded cover image (the Media collection's
                         own prefix, MEDIA_PREFIX)

    conversion/{job}/input/   where an upload lands before it is filed

Everything is derived from the id in `domain/bookStorage.ts`, and there
is nothing else to derive it from. Seven names, the same for every book.

This replaced two earlier schemes on 2026-09-18, and what it deleted is
the argument for it. Keys were built from a **stem** — the name of the
first file uploaded — which had to be unique across the whole library,
so it carried an incrementing number (`scan`, `scan-2`), a footprint
check that reserved every slot the stem *would* occupy so a book could
not end up as `scan.docx` beside `scan-2.epub`, and a bucket lookup per
upload to find a free one. All of it existed to make one flat namespace
behave like a folder. A folder per id is unique by construction, so
`stemFromFilename`, `bookStem`, `numberedStem`, `stemFootprint` and
`freeStem` are gone, `lib/bookObjects.ts` with them, and so is
`masterKey` — Adobe's exported master now lands at the same
`artifactKey(id, 'docx')` as a built one, which it always should have.

**The uploaded filename is not in the key, and never needs to be.** It
is a fact about the book, recorded on the book: `conversion.sourceFilename`
for the master source and `filename` on each entry of
`conversion.sources`, which is what the upload panel and the account
page display. Encoding it in the key made it *look* preserved while
quietly mangling it — the stem stripped punctuation, collapsed spaces,
truncated at 80 characters and appended a collision number, so what a
listing showed was never quite what anyone uploaded.

**Re-uploads are caught by content, not by name.** `conversion.sourceHash`
is a SHA-256 of the bytes, indexed, and `alreadyExported` in
`lib/masterPipeline.ts` looks for a twin before paying Adobe for an
export — attaching the master the twin already has instead. Names could
never have done this job: two readers both have a `scan.pdf`, and the
same scan renamed is still the same scan. Worth knowing that the hash is
currently written only in the export path, so most rows predate it and
carry none; widening it to every intake is the obvious next step and has
not been taken.

**Never build a key from the slug.** An editor can correct a slug, and a
corrected title renames the link on its own, so a key built from one
would move when a book is renamed. An id does not change, ever.

**A slug is the book's name and nothing else.** It used to carry the
upload's job id as an eight-character suffix, which made every link read
like `100556018-讓生命恢復純淨-035942b5` — the scanner's filename and a
random tail, shared by a reader who wanted to say what the book was. The
suffix bought uniqueness the title already gives: titles are unique in
this collection, so `domain/slug.ts` builds the slug from the title
alone and `lib/bookSlug.ts` counts a `-2` onto it only when the name is
genuinely taken. What a reader copies now reads as the book.

Two rules bound the rename. **Only a generated slug is rebuilt**: with
no suffix left to mark one, a slug counts as generated when it is the
*previous* title's slug, with or without its number, so one an editor
wrote by hand is still never touched. And **the rename lives in a
`beforeChange` hook on the books collection**, not in the screen that
happens to save the title — it was in one screen, the uploader's, and
every book an administrator retitled kept the filename in its URL. A
renamed book's old URL stops working, which is the honest cost and the
reason this is keyed on the title actually changing rather than run on
every save.

The backfill is `20260919_210000_title_slugs`, which rewrites every slug
still carrying the old suffix. Its `down` restores nothing: the job id
it would put back is not recoverable from the row, and a link built on
one was never worth keeping.

**The path is not the link.** A book still reaches its objects through
the keys it stores, read back and never recomputed, and that rule did
not relax because the keys became derivable. It is what let the layout
change at all: a rebuild overwrites the object the book points at
instead of filing a second one, and a row left on an older key keeps
working. The derivation names a *new* object; the stored key finds an
existing one.

Uploads land in a staging area that a lifecycle rule sweeps after 30
days, which is why every source is also filed under its own book
(BOOKS.md 5) rather than left where it was uploaded.
