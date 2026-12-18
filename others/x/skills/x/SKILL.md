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
x post    "<text>" [--photo P]... [--reply-to ID]  # → {"id", "url"}
x replace <id> "<text>" [--photo P]...   # → {"id", "url", "replaced", "warning"?}
x delete  <id>                           # a post already gone counts as deleted
```

`--text-file F` reads the text from a file instead, for anything with
newlines or quotes. `P` is a local path or an `http(s)` URL; at most 4.

## Rules

- **Show the exact text and photos and get a yes before `post`, `replace` or
  `delete`.** Each one is public at once, and X charges for every post.
  Run `x check` first and fix any problem it names.
- **Include a photo whenever possible.** If the request comes without one,
  look for a fitting image the owner already has (one named in the request,
  or from the project or page the post is about) and offer it with the draft.
  If none fits, say the post will go out as text only. A photo costs no
  characters.
- Stay within the free tier's 280: Premium long posts are not used. Write
  `x check`'s count, not a hand count, into the draft: CJK and emoji count 2,
  every link 23.
- Never like, follow, reply, repost or message: this tool only publishes and
  deletes the owner's own posts. `--reply-to` is only for threading a post
  under one of the owner's own posts, never under someone else's.
- Relay the `url` from the output. A `warning` on `replace` means the new post
  is up but the old one is still there: say so, with the old id, so it can be
  deleted with `x delete <id>`.

## Exit codes

- `0` done.
- `2` / `INVALID` — the post breaks one of X's limits; the message says which.
- `3` / `NO_KEYS` — keys missing; see Setup in `~/ws/ops/others/x/README.md`.
- `1` anything else, usually X's own error text; report it verbatim.
