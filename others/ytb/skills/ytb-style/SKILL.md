---
name: ytb-style
description: The owner's style rules for turning a processed recording into a finished YouTube video — cut still time, add short funny on-screen text that never covers the subject (little or none on nature), and add mood-matched music from their YouTube Audio Library folder
argument-hint: "<slug in ~/Movies/Youtube/ready, or 'all'>"
---

# YouTube Video Style

How every video on the channel should be finished. Request: $ARGUMENTS

This runs after `ytb process` and before `publish` (see the `ytb` skill). Each
`~/Movies/Youtube/ready/<slug>/` has an `edit.json`. You write it, and
`ytb render <slug>` builds `video.mp4` from the cut footage in
`work/<slug>/base.mov`. Commands are `ytb <command>`, the launcher on PATH.

## 0. Prefer Shorts

If the finished video can be a Short (3 minutes or less after pacing and
trimming), make it one. Portrait footage already is. Landscape footage that
fits is turned vertical by `process`: the whole frame, uncropped, sits on a
blurred 9:16 fill. Put on-screen text in the blurred bands above and below the
picture. They never cover the subject.

Keep it landscape only when a Short would ruin it, for example a wide
screen-recording demo whose details are unreadable at that size. Ask the
owner first. If they agree, set `"prefer_short": false` in
`work/<slug>/plan.json` and run `process` again.

## 1. Reduce still and near-still time

`process` already handles this.
- **Calm stretches are sped up 4×** in camera and screen footage without much
  speech. A stretch counts when it lasts 3 s or more, and brief movements up to
  1 s don't break it. Half a second at normal speed is kept at each edge.
- **Pauses are cut from talks**, with padding kept.

Check the result: watch the timing in `work/<slug>/clip_*.graph`, or extract a
few frames. Then fix it if needed:
- **Too aggressive**, for example the animal's slow movement is the point: set
  `"pace": false` in `work/<slug>/plan.json` and run `process <name>` again.
- **Not aggressive enough**: say so, and tune `STILL_MOTION` or `STILL_SPEED` in
  `others/media/media/pipeline.py`.

## 2. On-screen text: short, funny, only when it adds something

- **Nature, animals, scenery:** zero texts, or at most one short line, such as a
  wry caption at the opening. Let the footage carry it.
- **Talks and walks with talking:** one text per beat at most. A hook in the
  first 2 s, and a punchline or label where something happens.
- **Screen recordings:** short labels for what to look at, such as "tap here"
  or "before / after".
- **Writing the lines:**
  - A few words: under about 8 English words or 12 Chinese characters.
  - Playful or punny, said from the subject's point of view when it's an
    animal.
  - English, Chinese, or both, to match the video.
  - No emoji, because the font can't draw them and `render` refuses them.
- **Don't caption the obvious.** If a line only describes what the viewer can
  already see and isn't funny, leave it out.

**Never cover the subject.** Before placing any text, look at the frames over the
text's time span. Extract them with
`ffmpeg -ss <t> -i ready/<slug>/video.mp4 -frames:v 1 tmp/ytb_<slug>_<t>.jpg`,
or use `candidates/`. Then choose an `anchor` (`top`, `upper`, `center`, `lower`,
`bottom`, or a 0–1 fraction of the height) and an `x` (0–1, default 0.5) that
fall on sky, grass, wall or another empty area.
- Shorts keep text above 72% of the height, clear of YouTube's buttons and
  caption.
- **After rendering, extract a frame at the middle of each text's time and look
  at it.** Re-place and re-render if the text touches the subject, a face or an
  important detail.

```json
"texts": [
  {"text": "Going down... very carefully", "start": 0.5, "end": 3.0, "anchor": "bottom", "x": 0.35}
]
```

`start` and `end` are seconds in the finished video. `size` is optional (a
fraction of the short side, default 0.065). Each text fades in and out.

### Picture-in-picture, keyframes, masks, cutouts

`edit.json` also takes `overlays` (画中画), `camera` and `keys` (关键帧), `masks`
(蒙版), and `cutout` / `behind` (抠像). The fields and an example are in
`~/ws/ops/others/media/README.md`, section Layers. Use one only when it helps
the viewer see or laugh; most videos need none or one, and a nature video
at most a camera push.

- **Camera punch-in:** the subject is small in the frame, or a reaction is the
  joke. Zoom up to about 2×, as more goes soft. 0.3–0.5 s for a punch, 2 s or more
  for a slow push. End it at a cut between clips with `"ease": "cut"`.
- **Picture-in-picture:** a second angle, a close-up, a reaction. Put it on empty
  background, as for texts, with a `border` so it reads as separate.
- **Masks:** `blur` number plates, house numbers, strangers' faces and personal
  details on screen. This one is not a matter of taste: do it whenever they are
  readable, and key the mask to follow them. `dim` or `grey` with `outside` points at
  the subject in a busy frame.
- **Text behind the subject:** the strongest hook for an opening. Use a big `size`
  (0.15–0.2) and let the subject cover part of a character, never a whole one.
- **Pop-in text:** `"keys"` with `scale` 0.3 → 1.15 → 1 over about 0.4 s, on a
  punchline only.
- Find the `subject` box by looking at a frame. Make it about twice the
  subject's size, and give a new one after each cut.
- Use only the owner's own footage and pictures, or ones free to use, in
  `~/Movies/Youtube/overlays/`.
- **Look at several frames across each one** after rendering, not only the
  middle: cutouts can lose a part for a moment, and a blur must cover its target
  on every frame.

## 3. Music from the Audio Library, matched to the content

- **Where tracks come from.** The owner stars tracks in the YouTube Audio
  Library, and `ytb music-sync` downloads every starred track into
  `~/Movies/Youtube/music/<mood>/`, the folder named after the Library's own
  mood: angry, bright, calm, dark, dramatic, funky, happy, inspirational,
  romantic or sad. A track that needs attribution gets its credit text in a
  `.txt` with the same name. `ytb music` lists the tracks with their durations
  and attribution flags.
- **Pick by content:**
  - A squirrel's antics or a clumsy animal: funky or happy.
  - Scenery, a sunset or snow: calm or inspirational.
  - A walk around town: bright.
  - A talk: calm or bright, quiet, sitting under the voice, and with no sung
    vocals, because lyrics compete with the speaker. `ytb listen` reports
    vocals; wordless hums or vocal chops are acceptable.
  - A screen demo: bright.
  - Prefer a track at least as long as the video; shorter ones loop. Use
    `"start"` to skip a slow intro. Don't reuse the track from the last few
    uploads when another fits.
- **Listen before choosing.** You can't hear the tracks, so use two tools on
  each candidate:
  - `ytb listen <mood>/<track>` has Gemini describe how the track sounds:
    mood, instruments, vocals, each section, the ending, and what it suits.
    Choose by this, not by the title or mood folder. Its section times are
    rough guesses, so take timing from `beats`. The first time a track
    is heard costs an API call; after that it is cached. When choosing among
    many, `ytb listen --all` describes the whole folder once.
  - `ytb beats <mood>/<track>` measures tempo, the beat times (every 4th
    beat as a bar guide), quiet stretches and loudness by 5 s section in dB
    under the peak.
  Use them to:
  - Rule out a track whose energy fights the footage, such as a loud, even
    track under a calm scene, or one with a long quiet stretch inside the
    video's length.
  - Set `"start"` to a bar line, where the energy rises, rather than 0 s.
  - Put the punchline text on a bar line. `render` moves every text's start
    and end to a beat within 0.3 s by itself.
- **The cut follows the music.** `render` moves each cut between clips, each
  speed change and the end of the video onto the nearest beat it can reach,
  and the texts and captions move with the footage. It drops at most 1 s from
  the end of a clip, never cuts into words, and keeps the footage under a text.
  A text whose footage is cut away is dropped with a warning.
  - **Match the pace too:** a slow track for long, calm shots; a fast one for
    many short clips. Beat-fitting moves a cut by a fraction of a second, so it
    can't rescue a track of the wrong energy.
  - Text times in `edit.json` are those of `work/<slug>/base.mov`, the video
    before beat-fitting, so they stay right when the track changes.
  - `"beatSync": false` in `edit.json` leaves the cuts and texts alone.
  - It needs the original recordings. If one is gone, `render` says so and
    moves only the texts.
- **If no track fits, or the folder is empty,** say which mood is missing, and
  ask the owner to star one, then run `ytb music-sync`. Don't publish
  without music unless the owner agrees.
- **Copyright:** never mix music from outside that folder into a video.
  Commercial songs bring Content ID claims, and the platform's licensed sounds
  can't be added through the API. Never download audio from someone else's
  video, even one the owner likes; record its sound in `app-sounds.md`
  instead (below).

```json
"music": {"track": "funky/Some Track.mp3", "start": 0, "volume": 1.0},
"originalVolume": 0.6
```

- **How the mix works:**
  - **Nature:** the music sits at about -20 LUFS, with ambient sound at 0.6.
  - **Talks:** the music sits at about -30 LUFS and is pushed down further
    whenever someone speaks.
  - The whole mix ends at -14 LUFS.
  - **Adjusting:** `volume` scales the music, `originalVolume` scales the
    recording. Set `originalVolume` to 0 to drop wind or traffic completely.
  - **`originalVolume` means two things.** With music it is the recording's
    share of the mix, and the final -14 LUFS absorbs it; left out, nature
    gets 0.6 and talks 1.0. Without music it lowers the finished video
    below -14 LUFS, so it must be 0–1 (render refuses more, which would
    clip); left out, the recording stays at -14 LUFS.
- **Attribution:** `publish` adds the track's credit text to the description by
  itself.

### Music for Shorts: add it in the YouTube app

**For a Short, this is the default.** The owner prefers the sounds in
`~/Movies/Youtube/app-sounds.md`, first the ones heard on Shorts they linked,
over the Audio Library. Use the Audio Library only for long videos, or when the
owner asks for it. The app's sound library is licensed for Shorts, popular songs
included, so this is the one legal way to use them. The API can't attach a
sound, so:

1. Leave `music` null in `edit.json`, set `"originalVolume": 0` (silent),
   render, and get the texts approved. Make only the silent copy: the owner
   decided on 2026-12-09 to stop making a 10% one, since even 10% sounded loud
   on the phone and they always posted the muted one. Keep the recording only
   when it is the point, such as speech or birdsong, and ask first. Give a
   re-render a new filename, because Files on the phone keeps showing a cached
   file of the same name. Once posted, the mix is fixed: changing it means a new upload.
   Aim for 55–60 s, never over 60: the app adds a sound only to a Short of a
   minute or less, and the owner finds much under a minute too short.
   Choose the sound before the final render and look up its tempo by title
   and artist. Put it in `edit.json` as `"tempo": {"bpm": 96, "first": 0}`,
   `first` being the second of the video where the first beat falls. `render`
   then cuts to that tempo. This is approximate: the looked-up tempo can be
   half or double the felt one, and live recordings drift. In the app, drag the
   sound so a strong beat starts the video, then check that a later cut still
   lands on the beat.
2. `ytb phone <slug>` copies the video to `iCloud Drive/YouTube/<slug>.mp4`.
   It skips a render that is already there. This Mac has no Photos library,
   so the video goes through iCloud Drive and the Files app.
3. Post it from the iPhone:
   - **With computer use** (Claude desktop app, Computer use on): request
     access to iPhone Mirroring. In the mirrored **Files** app, open
     iCloud Drive → YouTube → `<slug>.mp4`, then tap **Share → Save Video**.
     In the YouTube app, tap **+ → Short**, pick that video (the newest in
     Recents), and tap **Add sound**. Search for a sound that fits by the
     music rules above, preferring the owner's list in
     `~/Movies/Youtube/app-sounds.md`: a sound heard on a Short they linked
     is added from that Short (sound name → **Use this sound**), the others by
     searching the title. You can't hear songs, so choose by title, genre and
     mood tags, and say so. When the owner sends a Short whose sound they like,
     read its sound credit from the page and add a row to that file. Stop before the final upload tap: show the owner
     the screen and the chosen sound, and tap upload only after they say yes.
   - **If Mirroring times out connecting** ("Connecting to iPhone" then
     "Timed Out", every retry), the Mac's Continuity daemon is stuck:
     `killall rapportd sharingd` (they respawn at once), then **Connect**
     again. Found 2026-12-21: quitting Mirroring, toggling the phone's
     Bluetooth and re-locking it didn't help; this did, with no phone
     restart. The phone must still be locked, and "ended due to iPhone use"
     means it was unlocked.
   - **Mirroring gotchas:** background typing and drags don't reach the
     phone (a drag is a long-press and opens home-screen edit mode), so
     take full-screen control to type a search. The Short camera remembers
     its length: set it to **60s** before picking the video, or the trim
     screen cuts it to 15 s. Replace any sound left from a previous Short.
   - **Without it,** the owner does those taps on the phone. The title
     doesn't matter.
4. `ytb adopt <slug>` (a dry run) shows which upload it will update, by
   default the newest. Confirm it's the right video, then run `--yes`. That
   applies the title, description, tags, privacy, captions and playlist, and
   moves the folder to `uploaded/`.

Videos uploaded through the app aren't affected by the API project's audit, so
they go public as set.

## Finish

1. `ytb render <slug>`, then check the text frames as described above.
2. `render` regenerates the thumbnail candidates from the finished video, so
   choose `thumbnail.jpg` after the final render. It doesn't apply to Shorts.
3. Show the owner the texts, the chosen track and the new length alongside the
   `meta.json` draft. Publish only after they approve.
