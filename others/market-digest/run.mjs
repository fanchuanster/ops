import { execFile } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { parseArgs, promisify } from "node:util"
import { CHANNEL_ID, composeThread, headers, parseBullets, parseFeed, parseListing, pickVideo, summaryPrompt, threadDone, vttText } from "./digest.mjs"

const run = promisify(execFile)
const HERE = dirname(fileURLToPath(import.meta.url))
const STATE_DIR = join(HERE, "state")
const STATE_FILE = join(STATE_DIR, "posted.json")
const X_CLI = join(HERE, "..", "x", "x.mjs")
const FEED = `https://www.youtube.com/feeds/videos.xml?channel_id=${CHANNEL_ID}`
const LIVE_TAB = `https://www.youtube.com/channel/${CHANNEL_ID}/streams`

const log = (message) => console.log(`${new Date().toISOString()} ${message}`)

const loadState = () => (existsSync(STATE_FILE) ? JSON.parse(readFileSync(STATE_FILE, "utf8")) : {})

function saveState(state) {
  mkdirSync(STATE_DIR, { recursive: true })
  writeFileSync(STATE_FILE, JSON.stringify(state, null, 2) + "\n")
}

const FEED_ATTEMPTS = 3
const STILL_LIVE = /is live|live event|premiere|upcoming|not yet available|will begin/i

async function fromLiveTab() {
  const args = ["--playlist-end", "3", "--ignore-errors", "--skip-download", "--print", "%(id)s\t%(timestamp)s\t%(title)s", LIVE_TAB]
  const stdout = await run("yt-dlp", args, { timeout: 180000 }).then((r) => r.stdout, (error) => error.stdout ?? "")
  const entries = parseListing(stdout)
  if (!entries.length) throw new Error("neither the feed nor the channel's Live tab listed a video")
  return entries
}

async function latestVideos() {
  let status = 0
  for (let attempt = 1; attempt <= FEED_ATTEMPTS; attempt++) {
    const res = await fetch(FEED, { signal: AbortSignal.timeout(30000) }).catch(() => null)
    if (res?.ok) return parseFeed(await res.text())
    status = res?.status ?? 0
    await new Promise((resolve) => setTimeout(resolve, attempt * 5000))
  }
  log(`feed: HTTP ${status} after ${FEED_ATTEMPTS} attempts; reading the Live tab instead`)
  return fromLiveTab()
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
    const file = fetched && readdirSync(dir).find((f) => f.endsWith(".vtt"))
    return file ? vttText(readFileSync(join(dir, file), "utf8")) : null
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

function summarize(video, text) {
  return new Promise((resolve, reject) => {
    const child = execFile("claude", ["-p", "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--output-format", "text"],
      { timeout: 600000, maxBuffer: 10 * 1024 * 1024 }, (error, stdout, stderr) => (error ? reject(new Error(`claude: ${stderr || error.message}`)) : resolve(stdout)))
    child.stdin.end(summaryPrompt(video, text))
  })
}

async function post(text, replyTo) {
  const dir = mkdtempSync(join(tmpdir(), "market-digest-post-"))
  try {
    const file = join(dir, "post.txt")
    writeFileSync(file, text)
    const args = [X_CLI, "post", "--text-file", file, ...(replyTo ? ["--reply-to", replyTo] : [])]
    const { stdout } = await run("node", args, { timeout: 120000 })
    return JSON.parse(stdout)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

async function main() {
  const { values } = parseArgs({ options: { "dry-run": { type: "boolean" } } })
  const state = loadState()
  const { video, skip } = pickVideo(await latestVideos(), values["dry-run"] ? {} : state)
  if (skip) return log(`nothing to do: ${skip}`)
  log(`video ${video.id}: ${video.title}`)

  const done = values["dry-run"] ? {} : (state[video.id] ??= {})
  const langs = ["en", "zh"].filter((lang) => !threadDone(done, lang))
  if (langs.some((lang) => !done[lang]?.posts)) {
    const text = await transcript(video.id)
    if (!text) return log(`not ready: video ${video.id} has no Chinese subtitles yet; the next check is in 10 minutes`)
    const bullets = parseBullets(await summarize(video, text))
    const head = headers(video.published)
    for (const lang of langs) done[lang] ??= { posts: composeThread(head[lang], bullets[lang]), ids: [] }
  }
  if (values["dry-run"]) return console.log(langs.map((lang) => done[lang].posts.join("\n\n— reply —\n\n")).join("\n\n=====\n\n"))
  saveState(state)

  for (const lang of langs) {
    const thread = done[lang]
    while (thread.ids.length < thread.posts.length) {
      const { id, url } = await post(thread.posts[thread.ids.length], thread.ids.at(-1))
      thread.ids.push(id)
      saveState(state)
      log(`posted ${lang} ${thread.ids.length}/${thread.posts.length}: ${url}`)
    }
  }
}

main().catch(async (error) => {
  const message = error instanceof Error ? error.message : String(error)
  console.error(`${new Date().toISOString()} FAILED: ${message}`)
  await run("osascript", ["-e", `display notification ${JSON.stringify(message.slice(0, 200))} with title "market-digest failed"`]).catch(() => {})
  process.exit(1)
})
