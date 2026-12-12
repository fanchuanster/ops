# ytb — YouTube channel manager

A CLI over the YouTube Data API v3. It uploads videos, edits listings one at a
time or in bulk, schedules publishing, sets thumbnails, deletes, and manages
playlists. This project is separate from NobleSee: its rules don't apply here.

- `listing.py`: pure rules (merging edits into what YouTube holds, the limits
  YouTube enforces, scheduling). Tested in `test_listing.py`.
- `youtube.py`: OAuth and the API calls.
- `outlet.py`: the YouTube profile for the editing engine (Shorts: vertical
  9:16 up to 3 minutes, text kept above the Shorts buttons, 1280×720
  thumbnails) and the `meta.json` draft. Tested in `test_outlet.py`.
- `studio.py`: publishing a finished folder, the phone copy, Audio Library sync
  and the queue.
- `edit.py`: the entry the editing container runs for `process`, `render` and
  `beats`.
- `ytb.py`: the command line, run through the `ytb` launcher (linked into `~/.local/bin`).
- Turning recordings into videos is the shared engine in `others/media` (see
  its README). The launcher sends `process`, `render`, `beats` and `box` to
  the engine's editing container.
- `skills/ytb/`: the Claude skill, linked from `~/.claude/skills/ytb`.

## Setup (once)

1. In Google Cloud Console, create a project (or reuse one) and enable
   **YouTube Data API v3**.
2. Set up the **OAuth consent screen** as External, then add your Google account
   under **Test users**.
3. Under **Credentials**, create an **OAuth client ID** of type **Desktop app**.
   Download its JSON to `others/ytb/.secrets/client_secret.json`.
4. Install and sign in:

   ```bash
   cd ~/ws/ops/others/ytb
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -e ../media
   ln -s ~/ws/ops/others/ytb/ytb ~/.local/bin/ytb
   ytb auth
   ```

   A browser opens. Choose the channel (a brand-account channel shows up as its
   own choice). The token is saved to `.secrets/token_default.json`. To manage a
   second channel, sign in with `--profile <name> auth` and pass the same
   `--profile` on every command for that channel.

`.secrets/` is gitignored. To keep secrets somewhere else, set `YTB_SECRETS_DIR`.

## Things that will bite

- **Uploads from an unverified API project stay private.** YouTube locks
  every video uploaded through `videos.insert` to private when the project was
  created after July 2020 and has not passed YouTube's API compliance audit.
  Videos can still be uploaded and edited, and you can make them public by hand
  in Studio. Removing the lock takes the audit form in the Google Cloud
  console. Uploads here default to public, so until the audit passes,
  `publish` warns when YouTube has overridden that.
- **Testing-mode refresh tokens expire after 7 days.** While the consent screen
  is in "Testing", you have to run `auth` again each week. Publishing the
  consent screen to Production removes the expiry. An app used only by its owner
  doesn't need Google's verification for that, though it shows an "unverified
  app" warning at sign-in.
- **Quota.** The default allowance is 10,000 units a day per project. Reads cost
  about 1 unit each. Uploads cost by far the most, so a handful of uploads a day
  is the practical limit. Your current usage is on the API's Quotas page in the
  console.
- **The Audio Library has no API.** `music-sync` drives YouTube Studio in a
  Chrome window of its own (`audiolib.mjs`, profile
  `~/.cache/claude-chrome-youtube`, debugging port 9334), signed in once by
  hand: Google refuses sign-in in a browser an automation framework started,
  so Chrome is launched normally and attached to. Stars belong to a channel,
  so that profile must be signed in to the account owning the channel `auth`
  authorised; exit 3 means sign in there, exit 4 means switch account. A
  track is filed under its Library mood, lower-cased, and one already present
  under any mood folder is not downloaded again.
- **The API cannot do everything Studio does.** End screens, cards, chapters
  beyond what the description timestamps give, monetisation, and Shorts-specific
  settings are Studio-only.

## Working folder

Files the tool writes, and relative input paths it can't find in the current
directory, go to `~/Movies/Youtube`. Set `YTB_DIR` to use another folder. So
`ytb upload clip.mp4 --thumbnail clip.jpg` picks both files up from there,
and `export` writes `~/Movies/Youtube/listings.json`.

## Pipeline: iPhone recordings to upload-ready videos

The editing engine, its container, the whisper models and every stage of
`process` are described in `others/media/README.md`. Install Docker (colima
here), and `brew install ffmpeg` for `import`, which still runs on the host.
What is specific to YouTube:

- **Shorts come first.** Landscape footage whose paced or trimmed length is 3
  minutes or less becomes a vertical 9:16 canvas, set by the short side
  (1080×1920 from 1080p). On a Short, on-screen text is kept above the Shorts
  buttons (no lower than 72% of the height).
- **Thumbnails** are 1280×720. Vertical video is placed on a blurred
  background.
- **The meta.json draft** is public, with no notifications. A vertical video
  of 3 minutes or less is a Short and gets `#Shorts` in its title. The
  description, tags and chapters are left for Claude to draft from the
  transcript and frames when asked (the `/ytb` skill).
- **The encoder bitrate is high on purpose.** YouTube re-encodes every upload
  anyway, so the hardware encoder at a high bitrate loses nothing.
- **`YTB_NATIVE=1 ytb process`** runs on the host, with the GPU but without
  vidstab.
- **`ytb box <command> [args]`** runs any command in the editing image with the
  work folder as the current directory. Use it for one-off OpenCV or librosa
  analysis, for example `ytb box python3 work/<slug>/script.py`. Keep such
  scripts under the work folder, because nothing else of the host is mounted.
- **To move to mini2,** clone the repo there, copy the models and the work
  folder, set `MEDIA_BOX_CPUS=2` and `MEDIA_BOX_MEMORY=3g`, and run the same
  `ytb` launcher there.

```
~/Movies/Youtube/
  inbox/            a file is one video; a folder is one video joined from its clips
  inbox/done/       sources move here after their video is published
  music/<mood>/     YouTube Audio Library tracks; <track>.txt beside one holds its attribution
  work/<slug>/      plan.json and intermediates; delete a folder to start that video over
  ready/<slug>/     video.mp4 thumbnail.jpg candidates/ captions.srt transcript.txt meta.json
  uploaded/<slug>/  the same, after publish, with videoId in meta.json
```

```bash
ytb music                     # Audio Library tracks in ~/Movies/Youtube/music/<mood>/
ytb music-sync                # download the channel's starred Audio Library tracks there
ytb render <slug>             # rebuild video.mp4 from edit.json (texts, music)
ytb beats <mood>/<track>      # tempo, beats, quiet stretches, loudness by 5 s; cached as <track>.beats.json
ytb box <command> [args]      # run anything in the editing container, e.g. python3 with OpenCV
ytb listen <mood>/<track>... | --all [--again]  # Gemini describes how a track sounds; cached as <track>.listen.json
ytb import                    # move ~/Downloads/Weixin* into the inbox as wechat-<HHMMSS>.mp4
ytb process [name ...] [--kind talk|nature|screen]
ytb queue
ytb publish <slug> [--yes]
ytb phone <slug>                 # copy video.mp4 to iCloud Drive/YouTube/<slug>.mp4 for the iPhone
ytb adopt <slug> [video_id] [--yes] # apply meta.json to a video uploaded in the YouTube app (newest by default)
```

`publish` is a dry run that prints what will be sent. With `--yes` it uploads
the video, sets the thumbnail (not on Shorts, where the API can't set one) and
adds captions and playlists. A failure in any of those extras only warns, since
the video is already up. It then records the `videoId`, moves the folder to
`uploaded/`, and moves the sources to `inbox/done/`. It refuses a folder that
already has a `videoId`.

### Listening

`ytb listen` has Gemini describe how a track sounds, and `ytb beats` measures
where it changes. Both are explained in `others/media/README.md`. The Gemini
key is read from `GEMINI_API_KEY`, or else from `~/ws/kj/.env`
(`YTB_GEMINI_ENV` names another file), so it is never copied here.

## Commands

```bash
ytb channel                                   # name, id, totals
ytb list [--limit 25] [--privacy private] [--json]
ytb show VIDEO_ID                             # full API record
ytb upload clip.mp4 --title "..." --description-file desc.txt \
    --tags "books,reading" --category 27 --thumbnail thumb.jpg \
    --playlist PLxxxx --publish-at 2026-12-24T18:00 [--notify]
ytb update VIDEO_ID --title "..." --add-tags kindle --privacy unlisted [--dry-run]
ytb update VIDEO_ID --publish-at none         # cancel a schedule
ytb thumbnail VIDEO_ID thumb.jpg
ytb delete VIDEO_ID [--yes]                   # without --yes it only shows the video
ytb playlists | playlist-create TITLE | playlist-add PL VID... | playlist-remove PL VID...
ytb categories [--region CA]
```

To edit in bulk, run `ytb export`, change the file,
and then run `ytb apply listings.json`. That prints a field-by-field diff
and sends nothing. Run it again with `--yes` to send. Only `title`,
`description`, `tags`, `categoryId`, `privacyStatus`, `publishAt` and
`selfDeclaredMadeForKids` are applied.

How edits are applied: `videos.update` replaces the whole `snippet` or `status`
it is sent, so a partial edit would wipe the fields it leaves out. `update`
reads the current video, merges your fields into it, and validates the result
against YouTube's limits before sending. A scheduled `--publish-at` forces
privacy to private, because that is how YouTube schedules. Making a video
public clears its schedule.
