# x — post to X from the command line

Publishes, replaces and deletes the owner's X posts through X's v2 API. It
needs plain Node only, with no installs. This project is separate from NobleSee:
its rules don't apply here.

- `post.mjs`: pure rules. The OAuth 1.0a signature, the length X counts, and
  the limits (280 weighted characters, 4 photos). Tested in `x.test.mjs`.
- `api.mjs`: the X calls (`POST /2/media/upload`, `POST /2/tweets`,
  `DELETE /2/tweets/:id`) and the replace sequence. `post --reply-to ID`
  threads a post under the owner's own post, for content longer than 280
  (market-digest uses it).
- `x.mjs`: the command line, run through the `x` launcher.
- `skills/x/`: the Claude skill.

## Setup (once)

1. In the X developer portal, set the app's permission to **Read and write**.
   Then generate the **access token and secret** for the posting account. A token
   made before the permission change can only read.
2. Store the four keys in OpenBao under `general/x`. The `x` launcher reads them for
   each command. Keys in the environment win, then `others/x/.secrets/x.env`
   (gitignored), which market-digest uses on mini2.

3. Link the launcher and the skill:

   ```bash
   ln -s ~/ws/ops/others/x/x ~/.local/bin/x
   ln -s ~/ws/ops/others/x/skills/x ~/.claude/skills/x
   ```

Tests: `node --test others/x/`.

## Why it is built this way

- **It came from kj.** X was a channel in recirc's console, an "info post"
  pushed to Reddit, X or both. Posting to X has nothing to do with selling
  goods, so it moved here as a standalone tool. kj no longer knows about X.
- **The API, not a browser.** X has an official API for creating and deleting
  posts, so there is no sign-in to keep alive and no page to scrape.
- **OAuth 1.0a with static keys.** User-context keys never expire, so nothing
  refreshes or stores tokens. Each request is signed with HMAC-SHA1 using
  `node:crypto`. The signer is checked against X's documented example.
- **The length is X's weighted count.** A link counts as 23, with or without
  `http`. A CJK character or an emoji sequence counts as 2. Counting
  `.length` would let a Chinese post through that X then refuses.
- **Replace is create-then-delete.** X can't edit a post, so a change publishes
  a new one first and only then deletes the old one. A failure leaves the old
  post up instead of leaving nothing. When X refuses the new post as a duplicate
  of the old one, the old one goes first. When the old one can't be deleted, the
  new post stays and the output warns with its id.
- **Media goes to `POST /2/media/upload`** as one multipart request with
  `media_category=tweet_image`. That is enough for photos. Video would need the
  chunked INIT/APPEND/FINALIZE flow, and nothing has asked for it.
