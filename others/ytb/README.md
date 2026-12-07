# ytb — YouTube channel manager

A CLI over the YouTube Data API v3. It uploads videos, edits listings one at a
time or in bulk, schedules publishing, sets thumbnails, deletes, and manages
playlists. This project is separate from NobleSee: its rules don't apply here.

- `listing.py`: pure rules (merging edits into what YouTube holds, the limits
  YouTube enforces, scheduling). Tested in `test_listing.py`.
- `youtube.py`: OAuth and the API calls.
- `pipeline.py`: pure rules for turning recordings into an upload (kind,
  trimming, canvas, bitrate, filter graphs, Shorts). Tested in `test_pipeline.py`.
- `media.py`: ffprobe, ffmpeg and whisper.cpp calls.
- `studio.py`: the pipeline's stages, and publishing a finished folder.
- `ytb.py`: the command line, run through the `ytb` launcher (linked into `~/.local/bin`).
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
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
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

Install once: `brew install ffmpeg whisper-cpp`. Then put
`ggml-large-v3-turbo.bin` (from huggingface.co/ggerganov/whisper.cpp) and
`ggml-silero-v5.1.2.bin` (from huggingface.co/ggml-org/whisper-vad) in
`~/.cache/whisper`, or set `YTB_WHISPER_MODELS` to wherever they are.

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
ytb import                    # move ~/Downloads/Weixin* into the inbox as wechat-<HHMMSS>.mp4
ytb process [name ...] [--kind talk|nature|screen]
ytb queue
ytb publish <slug> [--yes]
ytb phone <slug>                 # copy video.mp4 to iCloud Drive/YouTube/<slug>.mp4 for the iPhone
ytb adopt <slug> [video_id] [--yes] # apply meta.json to a video uploaded in the YouTube app (newest by default)
```

`process` runs these stages. Each one skips work that is already done.

1. **Probe and classify.** Clips are ordered by their recording time, and the
   slug is that date plus the item's name, both in local time. A video is
   camera footage when it has camera tags (`com.apple.quicktime.make`) or a
   camera shape (16:9, 4:3 or square). That second test matters because
   WeChat strips the tags and re-encodes to 720×1280. Anything else, such as
   an iPhone screen at about 19.5:9, is a screen recording. For camera
   footage, whisper
   measures how much of the audio is speech: 35% or more makes it a talk,
   less makes it nature/walk. The result goes to `work/<slug>/plan.json`.
   Edit `kind` or `trim` there, or pass `--kind`, and run again.
2. **Pace.** When `trim` is not set, calm stretches are sped up 4×. Motion is
   the largest change between frames in any cell of a 12-wide grid, so a small
   animal moving counts while hand shake doesn't. A cell value under 4.5,
   averaged over half a second, is calm. Calm stretches of 3 s or more are
   sped up, merging across movements of up to 1 s and keeping 0.5 s at each
   edge. Speeding up was chosen over cutting so an animal doesn't jump around
   the frame. Set `pace: false` in `plan.json` to turn it off.
   **Trim** (only when `trim` is set, i.e. mostly speech). Silences longer
   than 0.7 s are cut, keeping 0.25 s of padding on each side. If cutting
   would keep less than 20% of a clip, the clip is left whole.
3. **Encode each clip** onto the canvas, with the frame rate snapped to
   24/25/30/50/60.
   - **Canvas:** the first clip's shape, except that Shorts come first. When
     the paced or trimmed length is 3 minutes or less, landscape becomes a
     vertical 9:16 canvas, set by the short side (1080×1920 from 1080p).
     `prefer_short: false` in `plan.json` turns this off.
   - **Clips of another shape** sit whole on a blurred, scaled-up copy of
     themselves instead of black bars.
   iPhone HDR (HLG) is converted to SDR BT.709 on the GPU with `scale_vt`.
   All audio gets an 80 Hz high-pass to cut wind and rumble, and talks also
   get FFT denoising. The encoder is `h264_videotoolbox` at 12 Mbps for
   1080p, 24 Mbps for 1440p and 45 Mbps for 4K. YouTube re-encodes every
   upload anyway, so the hardware encoder at a high bitrate loses nothing.
   A clip is re-encoded only when its filter graph changes.
4. **Join** with stream copy into `work/<slug>/base.mov`.
4b. **Render** `ready/<slug>/video.mp4` from `base.mov` and `edit.json`:
   - On-screen texts are drawn with Pillow in Hiragino Sans GB W6, white with
     a black outline, and overlaid with fades. This ffmpeg build has no
     `drawtext` or libass, and the font can't draw emoji.
   - Music is levelled to -20 LUFS under nature and -30 LUFS under speech,
     where it is also ducked by a sidechain compressor.
   - The mix is normalised to -14 LUFS, what YouTube plays at.
   - The video is stream-copied when there are no texts.
5. **Captions.** whisper.cpp runs on `base.mov`, before music is added, with voice detection
   on, so ambient noise doesn't turn into invented text. It writes
   `captions.srt` and a timestamped `transcript.txt`. Videos with no speech
   get neither.
6. **Thumbnails.** Six candidates, spread across the video, go in
   `candidates/`, and `thumbnail.jpg` starts as candidate 3. Vertical video
   is placed on a blurred 1280×720 background.
7. **meta.json draft.** The draft is public, with no notifications. A
   vertical video of 3 minutes or less is a Short and gets `#Shorts` in its
   title. The description, tags and chapters are left for Claude to draft
   from the transcript and frames when asked (the `/ytb` skill).

`publish` is a dry run that prints what will be sent. With `--yes` it uploads
the video, sets the thumbnail (not on Shorts, where the API can't set one) and
adds captions and playlists. A failure in any of those extras only warns, since
the video is already up. It then records the `videoId`, moves the folder to
`uploaded/`, and moves the sources to `inbox/done/`. It refuses a folder that
already has a `videoId`.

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
