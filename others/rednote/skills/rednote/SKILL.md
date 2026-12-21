---
name: rednote
description: Make and schedule the owner's 小红书 (RedNote) notes for the tax practice — process and render a video note, compose an image note from text cards and photos, check it, show it for approval, and publish it on the creator site — now by default, or scheduled for a Toronto time. Never comments, likes, follows or messages
argument-hint: "<what to do, e.g. 'make an image note about the RRSP deadline' or 'publish rrsp-deadline' or 'schedule rrsp-deadline for 2027-02-20 20:00'>"
---

# 小红书 Notes

Drives `~/ws/ops/others/rednote`, run as `rednote <command>` (the launcher on
PATH). Request: $ARGUMENTS

Read the `rednote-style` skill before writing any title, body or slide text.

## Folders

Everything lives under `~/Movies/Rednote` (or `$REDNOTE_DIR`):

| Folder | What is in it |
|---|---|
| `inbox/` | recordings the owner drops in for video notes |
| `overlays/` | clips, pictures and stickers that `edit.json` lays over a video |
| `work/<slug>/` | the engine's working files, including `captions.segments.json` |
| `ready/<slug>/` | a finished note: `note.json` plus `video.mp4` and `thumbnail.jpg`, or `slides/01.png…` |
| `scheduled/<slug>/` | notes the creator site has confirmed, with `at` (published or scheduled) in Toronto time |

## Commands

| Command | Does |
|---|---|
| `rednote process` | turns each recording in `inbox/` into a vertical 3:4 video with Chinese captions burned in, and writes `ready/<slug>/note.json` |
| `rednote render <slug>` | renders again after `edit.json` or the captions change |
| `rednote compose <slug>` | draws the slides of an image note from its `note.json` |
| `rednote check <slug>` | the site's limits and the content rules; exits 1 on any problem |
| `rednote approve <slug>` | prints the summary; with `--yes`, records the owner's approval |
| `rednote publish <slug>` | publishes now, with 定时发布 off; `--at "YYYY-MM-DD HH:MM"` schedules with 定时发布 for that Toronto time instead; `--dry-run` fills the form without submitting. `schedule` is the same command |
| `rednote queue` | notes in `ready` and `scheduled`, with their state |

## Video notes

1. `rednote process`, then read `work/<slug>/captions.segments.json`. Whisper
   mishears tax words: "RRSP" came out as "R.R.S.T." and 供款 as 公款. Fix
   every segment's `text`, then `rednote render <slug>`.
2. Write `title`, `body` and `topics` into `ready/<slug>/note.json`.
3. Edit by the `rednote-style` skill's editing rules: check the pacing, add
   short funny Chinese texts to `edit.json`, set the chosen sound's
   `"tempo"` if it will have one, render, and look at a frame for each text.
4. Look at `thumbnail.jpg`. It becomes the cover.

### Music

Suggest sounds from `~/Movies/Rednote/app-sounds.md`, first the ones heard on
notes the owner liked, then the top 100 and the 2026 list, matched by mood. Under
a talking video, suggest only 纯音乐 tracks. You can't hear them, so choose by
title, mood and fit, say so, and give the listen link. When the owner sends a
note whose sound they like, add a row to that file.

Never mix a song into `video.mp4`: the app licenses its library only inside
the app. The creator site has no music, so `rednote publish` posts the note
without a sound. A note with a sound is posted by the owner from the phone
after approval, and does not go through `publish`.

## Image notes

Write `ready/<slug>/note.json` by hand:

```json
{"kind": "images", "title": "…", "body": "…", "topics": ["加拿大报税"],
 "slides": [{"text": "cover line"}, {"photo": "receipt.jpg", "text": "caption"}, {"photo": "screen.png"}],
 "at": null, "approval": null}
```

Photos and screenshots sit in the note folder, used as they are. Add a `text` to a photo slide only when the owner asks, and in Chinese. A slide with only `text` is a
card. The first slide is the cover. Then `rednote compose <slug>` and open the
slides to look at them.

## Approval

Nothing is published or scheduled without the owner's yes.

1. `rednote check <slug>` must pass.
2. Show the owner every slide or the video and the thumbnail, the title, the
   body and the topics. It goes out as soon as it is approved unless the
   owner gives a time.
3. Only after the owner says yes to that exact note: `rednote approve <slug> --yes`.

Any edit after approval, even re-rendering one slide, withdraws it. Show
the note again.

## Publishing

- Publishing now is the default: `rednote publish <slug>`. Schedule only
  when the owner names a time.
- Times are always given and shown in Toronto time. The tool converts them
  to Beijing time for the site. A time skipped or repeated by daylight saving
  is refused.
- A scheduled time must be 1 hour to 14 days ahead.
- The browser is the owner's own Chrome profile
  `~/.cache/claude-chrome-rednote` on port 9335. If `publish` says the
  profile is not signed in, ask the owner to sign in in that window. Never
  sign in for them.
- When `publish` fails after submitting ("check the creator site by hand"),
  do not run it again. Ask the owner to look in 笔记管理 first: a second run
  could post the note twice.
- Every run, dry or real, leaves a draft in that profile's 草稿箱. They are
  local to the browser; delete them there.

## Never

- Post anything that isn't in Chinese. `check` refuses an English title,
  body or slide, and a video whose recording isn't Mandarin or Cantonese.
- Publish a note the owner has not approved.
- Comment, like, follow, reply or send messages.
- Put a website, email, phone number or WeChat ID in a note, or promise a
  refund. `check` refuses these; do not work around it.
- Show the owner's name, the account number or paths in anything posted.
