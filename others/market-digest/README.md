# market-digest — daily market bullets from 小翠時政財經 to X

Every weekday the channel posts a market show around 9:30 am Toronto time. This job
reads the newest video's Chinese subtitles and has Claude pick out the economy and
stock market topics. It then posts them to X twice: once in English and once in
Simplified Chinese. This project is separate from NobleSee: its rules don't apply here.

- `digest.mjs`: pure rules. Reading the feed, choosing the video, cleaning the
  subtitles, the prompt, and fitting the bullets into X's 280 count. Tested in
  `digest.test.mjs`.
- `run.mjs`: the feed fetch, `yt-dlp`, `claude -p` and posting through `../x`.
  `node run.mjs --dry-run` prints the two posts without sending them.
- `market-digest.plist`: the launchd job, run at 11:00, 12:30 and 15:00 local time.
- `state/posted.json` (gitignored): the X post ids for each video, so nothing is
  posted twice. `logs/run.log` (gitignored): every run.

## Setup (once)

```bash
brew install yt-dlp
cp ~/ws/ops/others/market-digest/market-digest.plist ~/Library/LaunchAgents/com.ops.market-digest.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.ops.market-digest.plist
```

The X keys come from `others/x` (see its README). To stop the job, run
`launchctl bootout gui/$(id -u)/com.ops.market-digest`.

## Why it is built this way

- **Subtitles plus Claude, not Gemini watching the video.** Downloading the
  subtitles is free, and a summary of about 20k tokens runs on the existing
  Claude plan. Having a model watch a 50-minute video would cost roughly 10 to
  100 times more.
- **Three runs a day.** A video that goes up late is still caught. The state file
  makes the later runs skip a video that is already posted. A video more than
  30 hours old is never posted, so weekends and a Mac that was off post nothing
  stale.
- **Two separate posts, one per language.** X counts a Chinese character as 2.
  Both languages in one post would leave room for about two bullets.
- **The code fits the post, not the model.** Claude returns bullets. The code adds
  the header and drops bullets from the end until the post fits. If even two
  bullets don't fit, it fails rather than post something cut off.
- **The RSS feed is flaky.** It answers 503 now and then, so it is retried 5
  times with backoff. A failure shows a macOS notification and goes to the log.
