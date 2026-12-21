---
name: ytb
description: Manage the owner's YouTube channel — list videos and stats, upload, edit titles/descriptions/tags/privacy, schedule publishing, set thumbnails, manage playlists, bulk-edit listings, delete
argument-hint: "<what to do, e.g. 'upload x.mp4 as unlisted' or 'list private videos'>"
---

# YouTube Skill

Drives `~/ws/ops/others/ytb/ytb.py`, a CLI over the YouTube Data API. Request: $ARGUMENTS

## Run

```bash
ytb [--profile <name>] <command> ...
```

Run `ytb <command> --help` to see the flags. The commands are `channel`, `list`,
`show`, `upload`, `update`, `export`, `apply`, `thumbnail`, `delete`,
`playlists`, `playlist-create`, `playlist-add`, `playlist-remove` and
`categories`.

If it fails with "not signed in" or a refresh error, the user has to run
`! ytb auth` themselves, because
it opens a browser. If there's no `client_secret.json`, walk them through
Setup in `others/ytb/README.md`.

## Recordings to videos

The user drops iPhone recordings into `~/Movies/Youtube/inbox/`: a file for
each video, or a folder of clips that make one video. The pipeline is
described in `others/ytb/README.md` under "Pipeline".

1. Most recordings arrive through WeChat as `~/Downloads/Weixin Videos*.mp4`.
   `ytb import` moves them into the inbox. They are already re-encoded to
   720p by WeChat, so they can't come out better than that. `ytb queue`
   shows what is waiting. Then run `ytb process`. It runs in the editing
   container on the CPU, at about 3× a clip's length for 1080p and much
   longer for 4K, so run it in the background. Camera footage is stabilized
   with vidstab by default (`stabilize` in `plan.json`). For analysis the
   pipeline doesn't do, such as tracking a subject with OpenCV, write a
   script under `~/Movies/Youtube/work/<slug>/` and run it with
   `ytb box python3 <path>`. Delete it when done.
2. Finish each video by the owner's style rules in the `ytb-style` skill: still
   time, on-screen text, layers (画中画, 关键帧, 蒙版, 抠像) and music in `edit.json`, then `ytb render <slug>`.
   Then draft `meta.json` yourself. Read
   `transcript.txt` when there is one, and look at the `candidates/*.jpg`
   frames. Recordings are from the Greater Toronto Area (GTA) unless the
   user says otherwise; say so in the description. Write the title in the language spoken, or bilingual Chinese and
   English to match the channel's existing titles. For a talk, add chapters
   to the description from the transcript's timestamps (the first must be
   `00:00`, with at least three, each 10 s or longer). Add tags, a category
   (`ytb categories`) and playlists (`ytb playlists`). Pick the
   thumbnail candidate that is sharpest and most telling, and copy it over
   `thumbnail.jpg`.
3. Show the user the draft and the chosen thumbnail. Edit until they approve.
4. `ytb publish <slug>` (dry run), then `--yes` once they say yes.
   If the owner uploads a Short in the YouTube app to add a sound there, use
   `ytb adopt <slug> [video_id]` instead (see `ytb-style`).

If the detected kind is wrong, for example a walk with lots of talking that
got trimmed, rerun with `ytb process <name> --kind nature`.

## Rules

- **Writes are outward-facing.** Reads (`channel`, `list`, `show`, `playlists`,
  `categories`, `export`) are free to run. Before an `upload`, `update`, `apply
  --yes`, `delete --yes` or a playlist change, show the user exactly what will
  change and get a yes. Use `update --dry-run` and `apply` without `--yes`
  to produce that preview.
- Upload **public** unless the user says otherwise, and never pass `--notify`
  unless they ask for it.
- Everything the work produces goes in `~/Movies/Youtube`: exports
  (`listings.json`), descriptions (`<video-name>.txt`, passed with
  `--description-file`), and thumbnails. A relative path that doesn't exist in
  the current directory resolves there, so a bare `clip.mp4` means
  `~/Movies/Youtube/clip.mp4`.
- When the user asks to "improve" titles, descriptions or tags, draft the
  changes in an exported JSON, show the diff from `apply` (a dry run), and
  only then send them.
- If an upload stays private even though public was asked for, the API project
  hasn't passed YouTube's audit. Tell the user (README, "Things that will
  bite"). Don't retry.
- Relay `YouTube API 403 quotaExceeded` as a quota limit that resets at
  midnight Pacific.
- **A playlist holds each video once.** An entry is only a pointer to a
  video, so a second entry is a duplicate with the same title and stats.
  `add_to_playlist` skips a video that is already there. After any
  playlist change, list the playlist's entries and check for repeats. To fix one, delete
  the extra entry by its playlist-item id. `playlist-remove` takes out every
  entry for the video, so use it only to remove the video entirely.
- A playlist add that 404s right after an upload is usually YouTube not yet
  knowing the new video. Retry with `playlist-add` a minute later before
  suspecting the playlist.
