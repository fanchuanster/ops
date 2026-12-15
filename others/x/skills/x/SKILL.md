---
name: x
description: Post to the owner's X (Twitter) account through X's official API — publish a post with up to 4 photos, replace one with new text or photos, delete one, or check that a draft fits X's 280-character count. One post at a time, only when asked
argument-hint: "post|replace|delete|check [text] [photos]"
---

# X

Posts to X with the owner's own API keys. Request: $ARGUMENTS

## Run

```bash
x check   "<text>" [--photo P]...        # length as X counts it, no network
x post    "<text>" [--photo P]...        # → {"id", "url"}
x replace <id> "<text>" [--photo P]...   # → {"id", "url", "replaced", "warning"?}
x delete  <id>                           # a post already gone counts as deleted
```

`--text-file F` reads the text from a file instead, for anything with
newlines or quotes. `P` is a local path or an `http(s)` URL; at most 4.

## Rules

- **Show the exact text and photos and get a yes before `post`, `replace` or
  `delete`.** Each one is public at once, and X charges for every post.
  Run `x check` first and fix any problem it names.
- Never like, follow, reply, repost or message: this tool only publishes and
  deletes the owner's own posts.
- Relay the `url` from the output. A `warning` on `replace` means the new post
  is up but the old one is still there: say so, with the old id, so it can be
  deleted with `x delete <id>`.

## Exit codes

- `0` done.
- `2` / `INVALID` — the post breaks one of X's limits; the message says which.
- `3` / `NO_KEYS` — keys missing; see Setup in `~/ws/ops/others/x/README.md`.
- `1` anything else, usually X's own error text; report it verbatim.
