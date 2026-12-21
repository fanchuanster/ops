import { execFile } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { parseArgs, promisify } from "node:util"
import { CHANNELS, channelVideos, composeThread, fitBullets, headers, parseBullets, parseFeed, parseListing, pickVideo, summaryPrompt, threadDone, tooFewBullets, vttText } from "./digest.mjs"

const run = promisify(execFile)
const HERE = dirname(fileURLToPath(import.meta.url))
const STATE_DIR = join(HERE, "state")
const STATE_FILE = join(STATE_DIR, "posted.json")
const X_CLI = join(HERE, "..", "x", "x.mjs")
const feedUrl = (channel) => `https://www.youtube.com/feeds/videos.xml?channel_id=${channel.id}`
const liveTab = (channel) => `https://www.youtube.com/channel/${channel.id}/streams`

const log = (message) => console.log(`${new Date().toISOString()} ${message}`)

const loadState = () => (existsSync(STATE_FILE) ? JSON.parse(readFileSync(STATE_FILE, "utf8")) : {})

function saveState(state) {
  mkdirSync(STATE_DIR, { recursive: true })
  writeFileSync(STATE_FILE, JSON.stringify(state, null, 2) + "\n")
}

const FEED_ATTEMPTS = 3
const STILL_LIVE_VIDEO = Symbol("still live")
const DUPLICATE = /duplicate/i
const STILL_LIVE = /is live|live event|premiere|upcoming|not yet available|will begin/i

async function fromLiveTab(channel) {
  const args = ["--playlist-end", "3", "--ignore-errors", "--skip-download", "--print", "%(id)s\t%(timestamp)s\t%(title)s", liveTab(channel)]
  const stdout = await run("yt-dlp", args, { timeout: 180000 }).then((r) => r.stdout, (error) => error.stdout ?? "")
  const entries = parseListing(stdout)
  if (!entries.length) throw new Error("neither the feed nor the channel's Live tab listed a video")
  return entries
}

async function latestVideos(channel) {
  let status = 0
  for (let attempt = 1; attempt <= FEED_ATTEMPTS; attempt++) {
    const res = await fetch(feedUrl(channel), { signal: AbortSignal.timeout(30000) }).catch(() => null)
    if (res?.ok) return parseFeed(await res.text())
    status = res?.status ?? 0
    await new Promise((resolve) => setTimeout(resolve, attempt * 5000))
  }
  log(`${channel.name} feed: HTTP ${status} after ${FEED_ATTEMPTS} attempts; reading the Live tab instead`)
  return fromLiveTab(channel)
}

async function transcript(videoId) {
  const dir = mkdtempSync(join(tmpdir(), "market-digest-"))
  try {
    const fetched = await run("yt-dlp", ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "zh", "--sub-format", "vtt",
      "-o", join(dir, "%(id)s.%(ext)s"), `https://www.youtube.com/watch?v=${videoId}`], { timeout: 180000 })
      .then(() => true, (error) => {
        if (STILL_LIVE.test(`${error.stderr ?? ""} ${error.message}`)) return false
        throw error
      })
    if (!fetched) return STILL_LIVE_VIDEO
    const file = readdirSync(dir).find((f) => f.endsWith(".vtt"))
    return file ? vttText(readFileSync(join(dir, file), "utf8")) : null
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

function summarize(channel, video, text) {
  return new Promise((resolve, reject) => {
    const child = execFile("claude", ["-p", "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--output-format", "text"],
      { timeout: 600000, maxBuffer: 10 * 1024 * 1024 }, (error, stdout, stderr) => (error ? reject(new Error(`claude: ${stderr || error.message}`)) : resolve(stdout)))
    child.stdin.end(summaryPrompt(channel, video, text))
  })
}

async function post(text, replyTo) {
  const dir = mkdtempSync(join(tmpdir(), "market-digest-post-"))
  try {
    const file = join(dir, "post.txt")
    writeFileSync(file, text)
    const args = [X_CLI, "post", "--text-file", file, ...(replyTo ? ["--reply-to", replyTo] : [])]
    const stdout = await run("node", args, { timeout: 120000 }).then((r) => r.stdout, (error) => {
      if (DUPLICATE.test(`${error.stderr ?? ""} ${error.message}`)) return null
      throw error
    })
    return stdout && JSON.parse(stdout)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

async function digest(channel, state, dryRun) {
  const videos = channelVideos(channel, await latestVideos(channel))
  const stillLive = new Set()
  for (;;) {
    const { video, skip } = pickVideo(videos, dryRun ? {} : state, new Date(), stillLive)
    if (skip) return log(`${channel.name}: nothing to do: ${skip}`)
    const outcome = await digestVideo(channel, video, state, dryRun)
    if (outcome !== STILL_LIVE_VIDEO) return
    log(`${channel.name}: video ${video.id} is live or upcoming; trying the one before it`)
    stillLive.add(video.id)
  }
}

async function digestVideo(channel, video, state, dryRun) {
  log(`${channel.name}: video ${video.id}: ${video.title}`)
  const langs = ["en", "zh"].filter((lang) => !threadDone(dryRun ? {} : state[video.key], lang))
  const done = dryRun ? {} : (state[video.key] ??= {})
  if (langs.some((lang) => !done[lang]?.posts)) {
    const text = await transcript(video.id)
    if (text === STILL_LIVE_VIDEO) {
      if (!dryRun && !Object.keys(done).length) delete state[video.key]
      return STILL_LIVE_VIDEO
    }
    if (!text) return log(`${channel.name}: not ready: video ${video.id} has no Chinese subtitles yet; the next check is in 10 minutes`)
    const head = headers(video.published, channel)
    const bullets = parseBullets(await summarize(channel, video, text))
    for (const lang of ["en", "zh"]) {
      const { kept, dropped } = fitBullets(head[lang], bullets[lang])
      for (const bullet of dropped) log(`${channel.name}: dropped a ${lang} bullet too long for one post: ${bullet}`)
      bullets[lang] = kept
    }
    const tooFew = tooFewBullets(bullets)
    if (tooFew) {
      if (!dryRun) saveState(Object.assign(state, { [video.key]: { skipped: tooFew } }))
      return log(`${channel.name}: skipped video ${video.id}: ${tooFew}`)
    }
    for (const lang of langs) done[lang] ??= { posts: composeThread(head[lang], bullets[lang]), ids: [] }
  }
  if (dryRun) return console.log(langs.map((lang) => done[lang].posts.join("\n\n— reply —\n\n")).join("\n\n=====\n\n"))
  saveState(state)

  for (const lang of langs) {
    const thread = done[lang]
    while (thread.ids.length < thread.posts.length) {
      const posted = await post(thread.posts[thread.ids.length], thread.ids.findLast(Boolean))
      thread.ids.push(posted?.id ?? null)
      saveState(state)
      const where = posted ? posted.url : "already on X, its id lost with an earlier reply; the rest goes under the post before it"
      log(`${channel.name}: posted ${lang} ${thread.ids.length}/${thread.posts.length}: ${where}`)
    }
  }
}

async function main() {
  const { values } = parseArgs({ options: { "dry-run": { type: "boolean" } } })
  const state = loadState()
  const failures = []
  for (const channel of CHANNELS) {
    await digest(channel, state, values["dry-run"]).catch((error) => failures.push(`${channel.name}: ${error instanceof Error ? error.message : error}`))
  }
  if (failures.length) throw new Error(failures.join("; "))
}

main().catch(async (error) => {
  const message = error instanceof Error ? error.message : String(error)
  console.error(`${new Date().toISOString()} FAILED: ${message}`)
  await run("osascript", ["-e", `display notification ${JSON.stringify(message.slice(0, 200))} with title "market-digest failed"`]).catch(() => {})
  process.exit(1)
})
