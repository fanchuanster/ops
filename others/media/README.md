# media — the shared editing engine

Turns recordings into finished videos, and photos into framed images, for every
outlet the owner publishes to. Today that means `others/ytb` (YouTube) and
`others/rednote` (小红书). The engine owns everything up to a rendered video in
`ready/`. Each outlet owns its own publishing.

The engine never imports an outlet. An outlet passes in a `Profile`
(`media/profile.py`) holding everything that differs by destination:

| Field | What it decides |
|---|---|
| `root_variable`, `default_root` | the outlet's working folder (`YTB_DIR` → `~/Movies/Youtube`) |
| `vertical_aspect`, `vertical_up_to` | landscape footage of at most `vertical_up_to` seconds becomes vertical at this aspect (YouTube: 16/9 up to 180 s) |
| `thumbnail_size` | size of the thumbnail candidates (YouTube: 1280×720) |
| `bottom_limit(width, height, seconds)` | how low on-screen text may sit, as a fraction of the height, or `None` (YouTube: 0.72 on Shorts, clear of the buttons) |
| `meta(plan, seconds, language, sources)` | the outlet's `meta.json` draft |
| `burn_captions` | draw the transcript onto the video |

- `media/pipeline.py`: pure rules (kind, trimming, pacing, canvas, bitrate,
  filter graphs, edit validation, music summaries). Tested in
  `tests/test_pipeline.py`.
- `media/ffmpeg.py`: ffprobe, ffmpeg and whisper.cpp calls.
- `media/stages.py`: the stages, `process` and `render`, plus the music folder.
- `media/textcard.py`: on-screen text drawn with Pillow.
- `media/layers.py`: pure rules for picture-in-picture, keyframes, masks and
  cutouts: their fields, validation and filter graphs.
- `media/scene.py`: draws and prepares those layers; `media/shapes.py` draws
  the masks, `media/matte.py` cuts a subject out with u2net.
- `media/gemini.py`: `listen`, Gemini describing a music track.
- `Dockerfile`, `requirements-edit.txt`, `box`: the editing container.

## Cutting to the beat

`process` joins the clips before any music is chosen, so `render` re-cuts them
when `edit.json` names a `music` track or a `tempo` (`{"bpm", "first"}`, for a
sound added later in a phone app, which is never a file here). The re-cut
goes to `clip_N.beat.mov` and `base.beat.mov`, apart from the files `process`
owns: overwriting those would make the next `process` discard corrected captions.
Text and caption times stay in `base.mov` time and are mapped at each render.

The cuts stay put, with a warning, when a source recording is gone, when
`base.mov` is not the length its plan would give, as with one assembled by hand,
or when the video is stabilized and this ffmpeg has no vidstab. Finding a
track's beats needs librosa, which only the container has; without it `render`
warns and leaves the timing alone. `"beatSync": false` turns it off.

ffmpeg's `trim` rounds each end of a segment to the nearest frame, so a real cut
is longer than the plan's sum, by over a second in a talk with 100 pauses.
Beats are placed by the rendered length (`rendered_length`), or later cuts would
drift off them.

`captions.srt` and `transcript.txt` in `ready/` follow the re-cut, so correct
the words in `work/<slug>/captions.segments.json`: `render` rewrites the `.srt`
from it whenever the cut moves.

## Layers: picture-in-picture, keyframes, masks, cutouts

Every one is a field of `edit.json`, drawn by `render`, so `work/<slug>/base.mov`
never changes. All times are seconds of `base.mov`, as for texts. Positions and
sizes are fractions of the frame: `x`, `y` are a centre, `width` is of the frame
width. Unknown fields and impossible values are refused with the reason.

```json
"overlays": [{"source": "overlays/reaction.mp4", "from": 2, "start": 5, "end": 9,
  "shape": "circle", "focus": [0.5, 0.3], "border": 0.03, "x": 0.75, "y": 0.2, "width": 0.35, "volume": 0,
  "keys": [{"at": 5, "y": -0.2}, {"at": 5.6, "y": 0.2}]}],
"camera": [{"at": 3, "zoom": 1}, {"at": 3.4, "zoom": 1.8, "x": 0.6, "y": 0.4}, {"at": 6, "zoom": 1, "ease": "cut"}],
"masks": [{"start": 8, "end": 12, "shape": "rounded", "aspect": 2, "x": 0.6, "y": 0.3, "width": 0.2, "effect": "blur"}],
"subject": [{"at": 13, "x": 0.5, "y": 0.45, "size": 0.45}],
"texts": [{"text": "谁在看我", "start": 13, "end": 16, "anchor": 0.42, "size": 0.2, "behind": true}]
```

| Field | Takes |
|---|---|
| `overlays` (画中画) | `source` (a video or picture, as a path inside the work root), `from` (start within a clip), `x` `y` `width` `rotate` `opacity`, `aspect` and `focus` (crop to a width/height ratio around a point), `shape`, `feather`, `border` (white), `fade`, `volume` (muted unless set), `cutout`, `behind`, `keys` |
| `camera` (关键帧) | keyframes of `zoom` (1 or more), `x`, `y`: a punch-in or a slow push on the footage |
| `masks` (蒙版) | `shape`, `x` `y` `width` `aspect` `rotate` `feather`, `effect` (`blur`, `pixelate`, `dim`, `grey`), `strength`, `outside` (affect everything but the shape), `keys` |
| `cutout` (抠像), on an overlay | `"subject"`, `{"subject": {"x", "y", "size"}}`, or `{"color": "#00ff00", "similarity", "blend"}` for a green screen |
| `behind: true`, on a text or overlay | goes behind the footage's own subject |
| `subject` | where the footage's subject is: a square box, `size` of the frame width, at a time |

- **Shapes** are `rect`, `rounded`, `circle`, `heart`, or a picture in the work
  root, where white shows. A mask also takes `"shape": "subject"`.
- **Keyframes** hold their first value before and their last after. Anything
  an item can animate goes in a key next to `at`; texts animate `scale` and
  `rotate`. `ease` says how a key is reached: `smooth` (default), `linear`, `cut`.
- **Order:** footage, masks, camera, things behind the subject, the subject,
  overlays, texts. Masks therefore stick to the footage when the camera zooms,
  and overlays and texts don't.
- **Beat re-cuts** move everything. Overlays snap to a beat like texts do, and
  so does each camera move. Masks move only with their footage and are never
  dropped while any of it remains, since one may be hiding a face or a plate.
- **Moves use the `perspective` filter**, not `zoompan` or `overlay` expressions,
  which place pictures on whole pixels and judder in slow moves.
- **A cutout needs a box when the subject is small.** Shown a whole frame, u2net
  picked a lamp post over the squirrel. With a box about twice the subject's size
  it was clean, and the box follows the subject from frame to frame. A box that is
  too tight fails. Give a new box after each cut between clips.
- **Choice of model:** ISNet took 0.8 s a frame against 0.3 s for u2net, and was
  no better on a boxed subject. The cutout is averaged over a few frames, which
  halved the flicker. A furry or dark subject can still lose a part, so look at it.
- Cutouts and prepared clips are cached in `work/<slug>/` as `matte_*` and
  `layer_*`. Cutouts need the container, as onnxruntime is only there.

## Install

Each outlet's venv installs the engine as an editable package, so edits take
effect without reinstalling:

```bash
cd ~/ws/ops/others/<outlet>
.venv/bin/pip install -e ../media
```

To work on the engine alone:

```bash
cd ~/ws/ops/others/media
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -e .
.venv/bin/python -m pytest
```

## Whisper

Put `ggml-large-v3-turbo.bin` (from huggingface.co/ggerganov/whisper.cpp) and
`ggml-silero-v5.1.2.bin` (from huggingface.co/ggml-org/whisper-vad) in
`~/.cache/whisper`, or set `MEDIA_WHISPER_MODELS` to wherever they are.

## Cutout model

Cutouts of a subject use `u2net.onnx` (Apache-2.0, 176 MB), from
github.com/danielgatis/rembg/releases/tag/v0.0.0, in the same folder as the whisper
models.

## Settings

| Variable | Default | |
|---|---|---|
| `MEDIA_WHISPER_MODELS` | `~/.cache/whisper` | whisper, voice-detection and cutout models |
| `MEDIA_FONT`, `MEDIA_FONT_INDEX` | Hiragino Sans GB W6 on the host, Noto Sans CJK SC Bold in the container | on-screen text |
| `MEDIA_BOX_MEMORY`, `MEDIA_BOX_CPUS` | `4g`, none | container limits |
| `MEDIA_LISTEN_MODEL` | `gemini-flash-latest` | the model `listen` uses |

Each falls back to its old `YTB_*` name (`YTB_WHISPER_MODELS`, `YTB_FONT`, `YTB_LISTEN_MODEL`, …),
so existing settings keep working.

## Editing container

The editing tools run in a Docker image, so the whole pipeline can move to
another machine with only a checkout and the models. The image holds Debian's
ffmpeg (with vidstab and zscale), a whisper.cpp built from a pinned tag, OpenCV,
librosa, onnxruntime and Noto Sans CJK. It holds no outlet's API client.

`box` builds the image `media-edit:<hash>` the first time, and again whenever
`Dockerfile` or a requirements file changes, because the tag is a hash of those
files. No code is copied into the image. The engine is mounted read-only at
`/engine`, which is on `PYTHONPATH`, and the calling outlet at `/app`, so an edit
takes effect without a rebuild. When the outlet has a `.secrets/` folder, it is
hidden behind an empty tmpfs, because editing has no use for credentials.

An outlet's launcher calls `box` with three variables set:

```sh
MEDIA_OUTLET="$here" MEDIA_ROOT_VARIABLE=YTB_DIR MEDIA_ROOT="$dir" \
  exec "$here/../media/box" edit.py "$@"
```

`box` then runs `python /app/edit.py "$@"`. `edit.py` is the outlet's container
entry. It imports only the engine and the outlet's profile. When the first
argument after the script is `box`, it runs the command that follows (default
`sh`) in the image, in place of the script.

- **The work folder is mounted at its own host path**, so the absolute paths in
  `plan.json` mean the same thing inside and outside the container.
- **The host's time zone is passed in as `TZ`.** Without it the container runs
  in UTC, and an evening recording gets the next day's slug and a second work
  folder.
- **No GPU in the container.** Docker on a Mac runs a Linux VM, so it can't use
  VideoToolbox or Metal. Encoding there is libx264 (CRF 17, capped at the
  plan's bitrate), HDR goes to SDR with zscale and a mobius tone map at the HLG
  reference white of 203 nits, and whisper runs on the CPU. A 12 s 1080p clip
  takes about 40 s from start to finish.
- **The text font is Noto Sans CJK SC Bold in the container.** Hiragino is an
  Apple system font, so it can't go into an image. Colima doesn't share
  `/System` with the VM, so it can't be mounted either.
- **Limits.** On mini2, set `MEDIA_BOX_CPUS` and `MEDIA_BOX_MEMORY` lower, for
  example `2` and `3g`. That machine has 8 GB shared with NobleSee and kj, and
  a 4K encode next to whisper can starve the site. `docker --context mini2`
  would not work, because the mounts name paths on the machine running the
  launcher.

## Working folder

```
<root>/
  inbox/            a file is one video; a folder is one video joined from its clips
  inbox/done/       sources the outlet has finished with
  music/<mood>/     tracks; <track>.txt beside one holds its attribution
  overlays/         clips, pictures, stickers and mask shapes for edit.json
  work/<slug>/      plan.json and intermediates; delete a folder to start that video over
  ready/<slug>/     video.mp4 thumbnail.jpg candidates/ captions.srt transcript.txt edit.json meta.json
```

Outlets add their own stages after `ready/`, such as `uploaded/` for YouTube.

## Stages

`process` runs these stages. Each one skips work that is already done.

1. **Probe and classify.** Clips are ordered by their recording time, and the
   slug is that date plus the item's name, both in local time. A video is
   camera footage when it has camera tags (`com.apple.quicktime.make`) or a
   camera shape (16:9, 4:3 or square). That second test matters because
   WeChat strips the tags and re-encodes to 720×1280. Anything else, such as
   an iPhone screen at about 19.5:9, is a screen recording. For camera footage,
   whisper measures how much of the audio is speech: 35% or more makes it a
   talk, less makes it nature/walk. The result goes to `work/<slug>/plan.json`.
   Edit `kind` or `trim` there, or pass `--kind`, and run again. `--kind` only
   resets `trim` and `stabilize` when it changes the kind, so a value set by
   hand survives a rerun with the same kind.
2. **Pace.** When `trim` is not set, calm stretches are sped up 4×. Motion is
   the largest change between frames in any cell of a 12-wide grid, so a small
   animal moving counts while hand shake doesn't. A cell value under 4.5,
   averaged over half a second, is calm. Calm stretches of 3 s or more are sped
   up, merging across movements of up to 1 s and keeping 0.5 s at each edge.
   Speeding up was chosen over cutting so an animal doesn't jump around the
   frame. Set `pace: false` in `plan.json` to turn it off.
   **Trim** (only when `trim` is set, that is, mostly speech). Silences longer
   than 0.7 s are cut, keeping 0.25 s of padding on each side. If cutting would
   keep less than 20% of a clip, the clip is left whole.
3. **Stabilize** (camera footage, when `stabilize` is true in `plan.json`, which
   is the default for talk and nature). vidstab measures each clip once into
   `work/<slug>/shake_<n>_<settings>.trf`, named for the detect settings so
   changing them measures again, and the encode applies it before scaling. The
   settings were tuned on a walking clip with deliberate fast pans. Correction
   is capped at 6% of the short side, within a fixed 8% zoom, and the rare
   uncovered edge is filled from the previous frame. vidstab's own choices were
   worse. `optzoom=1` zooms about 2× to hide every border over the whole clip,
   and adaptive zoom pumps, which measured shakier than no stabilization at
   all. Uncapped edge fill smears during pans. On that clip, the chosen
   settings cut OpenCV-measured jitter by about 16% on average and 27% at the
   95th percentile. vidstab doesn't fix rolling-shutter wobble.
   **Encode each clip** onto the canvas, with the frame rate snapped to
   24/25/30/50/60.
   - **Canvas:** the first clip's shape, except when the profile prefers
     vertical. When the paced or trimmed length is at most the profile's
     `vertical_up_to`, landscape becomes vertical at the profile's aspect, set
     by the short side. `prefer_short: false` in `plan.json` turns this off.
   - **Clips of another shape** sit whole on a blurred, scaled-up copy of
     themselves instead of black bars.
   iPhone HDR (HLG) is converted to SDR BT.709, on the GPU with `scale_vt` on
   the host, or with zscale in the container. All audio gets an 80 Hz
   high-pass to cut wind and rumble, and talks also get FFT denoising. On the
   host the encoder is `h264_videotoolbox` at 12 Mbps for 1080p, 24 Mbps for
   1440p and 45 Mbps for 4K. The container uses libx264 with the same caps. A
   clip is re-encoded only when its filter graph changes.
4. **Join** into `work/<slug>/base.mov`, with a 0.5 s crossfade at each cut
   between clips: the picture dissolves (`xfade`) and the sound crossfades
   at equal power (`acrossfade`), so a joined video doesn't jump from one
   recording to the next. Each crossfade overlaps the clips, so the video is
   that much shorter than its clips added up, and the beat re-cut counts each
   clip from where its crossfade starts. Set `transition` in `plan.json` to
   change the length, or to `0` for hard cuts. A cut gets no crossfade when
   either clip is shorter than three crossfades, and a beat re-cut that would
   make a clip that short keeps the cuts where they are. Plans written before
   crossfades have no `transition`, so they keep their hard cuts and their
   corrected captions. A join with crossfades is re-encoded; one without is
   a stream copy. `base.join` records the crossfades it was made with, and a
   change to them joins again.
5. **Render** `ready/<slug>/video.mp4` from `base.mov` and `edit.json`:
   - On-screen texts are drawn with Pillow, white with a black outline, and
     overlaid with fades, never below the profile's `bottom_limit`. Homebrew's
     ffmpeg has no `drawtext` or libass, and neither font can draw emoji.
   - Music is levelled to -20 LUFS under nature and -30 LUFS under speech,
     where it is also ducked by a sidechain compressor.
   - The mix is normalised to -14 LUFS.
   - When the profile sets `burn_captions`, each spoken segment of the
     transcript is drawn the same way, low on the frame (80% of the height,
     smaller type), for its own time span. Whisper mishears names and numbers,
     so read `transcript.txt` before publishing. To correct a caption, edit
     `work/<slug>/captions.segments.json` and run `render` again.
   - The video is stream-copied when there are no texts or layers.
6. **Captions.** whisper.cpp runs on `base.mov`, before music is added, with
   voice detection on, so ambient noise doesn't turn into invented text. It
   writes `captions.srt` and a timestamped `transcript.txt`. Videos with no
   speech get neither.
7. **Thumbnails.** Six candidates, spread across the video, go in
   `candidates/` at the profile's thumbnail size, and `thumbnail.jpg` starts as
   candidate 3. A frame of another shape is placed on a blurred background.
8. **meta.json draft**, from the profile's `meta`.

## Listening

Claude can't take audio as input, so `listen` has Gemini listen instead.
`beats` measures where the music changes; `listen` says what it sounds like:
mood, genre, instruments, vocals, energy, the track section by section, how it
ends, and what footage it suits or doesn't. It runs on the host, as it is only
an HTTP call. Set `GEMINI_API_KEY`, and set `MEDIA_LISTEN_MODEL` to change the
model from `gemini-flash-latest`.

- **Only tracks in the music folder are sent to Google.** Don't extend it to
  the owner's own recordings without asking.
- **Each track is compressed first**, to 64 kbit/s mono MP3, so even a long
  track fits in one request without the Files API.
- **Its section times are rough.** Gemini is told the track's length, and
  sections are clamped to it. Take timing from `beats`, and the character of
  the music from `listen`.
- **A description is cached** as `<track>.listen.json`, with the model that
  made it, so each track is heard once. Pass `--again` to redo it.
