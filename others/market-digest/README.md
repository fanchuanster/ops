# market-digest — daily bullets from two YouTube shows to X

It follows two channels, listed in `CHANNELS` in `digest.mjs`:

- **小翠時政財經**: a market show every weekday around 9:30 am Toronto time.
- **天亮論政** (章天亮): a live stream every evening, weekends included, from about
  8:45 pm. Only the full episodes count, the ones titled "天亮論政第N集". Shorts and
  the morning highlight clips are ignored.

For each show, the job reads the newest video's Chinese subtitles and has Claude
turn every point into a bullet. It then posts them to X as two threads: one in
English and one in Simplified Chinese. The same rules apply to both shows. The
evening threads begin with 🌙 and "evening rundown" / "晚间要点", so they are
easy to tell from the morning ones. This project is separate from NobleSee: its rules don't apply here.

- `digest.mjs`: pure rules. Reading the feed, choosing the video, cleaning the
  subtitles, the prompt, and fitting the bullets into X's 280 count. Tested in
  `digest.test.mjs`.
- `run.mjs`: the feed fetch, `yt-dlp`, `claude -p` and posting through `../x`.
  `node run.mjs --dry-run` prints the two posts without sending them.
- `market-digest.plist`: the launchd job. It runs every 10 minutes from 10:00 to 15:50
  and from 22:00 to 23:50 local time, and every run checks both channels.
- `state/posted.json` (gitignored): the X post ids for each video, so nothing is
  posted twice. The evening show's entries are keyed by episode number, not by
  video id, so a re-uploaded episode is not posted again. `logs/run.log` (gitignored): every run.

## Setup (once)

It runs on mini2, the home server, so it does not depend on the MacBook being
on. mini2 has no Homebrew: Node, `yt-dlp`, Deno (yt-dlp's YouTube runtime) and
Claude Code live in `~/.local/bin` there.

1. Copy the code. It runs from `~/srv`, not from the clone in `~/ws` that work
   happens in, so changing branches there can't change the job. This is also how
   to update it. The keys, state and log already on mini2 are never touched:
   `rsync -a --exclude logs --exclude state --exclude .secrets others/x others/market-digest mini2:srv/ops/others/`
2. On the MacBook, run `claude setup-token`. Put the token on mini2 in
   `others/market-digest/.secrets/claude.env` (gitignored, mode 600) as
   `CLAUDE_CODE_OAUTH_TOKEN=...`. The job loads that file when it exists.
3. On mini2, load the job:

```bash
cp ~/srv/ops/others/market-digest/market-digest.plist ~/Library/LaunchAgents/com.ops.market-digest.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.ops.market-digest.plist
```

The X keys come from `~/srv/ops/others/x/.secrets/x.env` on mini2. To stop the job, run
`launchctl bootout gui/$(id -u)/com.ops.market-digest`. Load it on one machine
only, or both will post the same show.

## Why it is built this way

- **A token, not the MacBook's login.** On macOS Claude Code keeps its login in
  the Keychain, and its refresh token rotates, so a copied session would log
  one machine out. `claude setup-token` makes a year-long token for the same
  plan. Renew it before it lapses, or the summaries fail.
- **Subtitles plus Claude, not Gemini watching the video.** Downloading the
  subtitles is free, and a summary of about 20k tokens runs on the existing
  Claude plan. Having a model watch a 50-minute video would cost roughly 10 to
  100 times more.
- **Every 10 minutes from 10:00.** The show is usually up by 10, but a live
  stream has no subtitles until it ends and YouTube processes it. Until then a
  run logs "not ready" and exits quietly; the next run tries again. The state
  file makes the runs after the post skip at the cost of one feed fetch, and
  launchd never starts a run while the previous one is still going. A video more than
  30 hours old is never posted, so weekends and a Mac that was off post nothing
  stale.
- **Funny, but never about Chinese politics.** The prompt asks for witty,
  metaphorical bullets that still say what happened, and forbids Chinese
  leaders, the Party and its sore subjects. The code also drops any bullet that
  names Xi Jinping or the Party, in case the model slips.
- **The source is not named in the posts.** The header has no "via", and Claude is
  never told the show's name: the prompt says "a YouTube show" and leaves out the
  title's episode tag. The prompt also forbids naming the show or its host. The
  code drops any bullet that names either show or host, in Chinese or in English. The bullets are a rewritten summary of the points, never quotes.
- **One thread per language.** X counts a Chinese character as 2, so mixing
  both languages would halve the room in every post.
- **Every point, as a thread.** One 280 post holds about 4 bullets, and a show
  makes far more points. The code packs the bullets in order into as many posts
  as they need and posts each under the one before. A bullet too long to fit in
  one post under the header is dropped and logged, never cut off. Failing the run
  instead would summarize again every 10 minutes and post nothing.
- **A thread survives a failure halfway.** The composed posts are saved before
  the first goes out, and each id as it is posted. The next run finishes the
  same thread instead of summarizing again and starting a second one.
- **Evening runs, and the morning ones catch up.** The evening stream ends around
  10 pm and its subtitles take an hour or more to appear. If they are not up by
  23:50, the next morning's runs post it, because it is still under 30 hours old.
  One channel failing does not stop the other in the same run.
- **Too few bullets means skip, not retry.** The evening show is mostly about
  Chinese politics, which the rules leave out. If fewer than 2 bullets survive,
  the episode is marked skipped in the state file. Otherwise every 10-minute run
  would summarize it again, each time with another Claude call.
- **A scheduled stream doesn't hide last night's episode.** The feed can list the
  next stream before it starts. A video that yt-dlp reports as live or upcoming is
  passed over for the newest finished one before it.
- **A lost reply doesn't stall a thread.** If X took a post but its reply never
  arrived, the retry gets "duplicate content". The job counts that post as done
  with no id, and posts the rest of the thread under the post before it.
- **The RSS feed is flaky.** It answers 503 now and then, so it is retried 5
  times with backoff. A failure goes to the log, and to a macOS notification that on mini2 nobody
  sees, so check `logs/run.log` there.
