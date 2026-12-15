import { execFile } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { parseArgs, promisify } from "node:util"
import { CHANNEL_ID, composePost, headers, parseBullets, parseFeed, parseListing, pickVideo, summaryPrompt, vttText } from "./digest.mjs"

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
    await run("yt-dlp", ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "zh", "--sub-format", "vtt",
      "-o", join(dir, "%(id)s.%(ext)s"), `https://www.youtube.com/watch?v=${videoId}`], { timeout: 180000 })
    const file = readdirSync(dir).find((f) => f.endsWith(".vtt"))
    if (!file) throw new Error(`video ${videoId} has no Chinese subtitles yet`)
    return vttText(readFileSync(join(dir, file), "utf8"))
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

async function post(text) {
  const dir = mkdtempSync(join(tmpdir(), "market-digest-post-"))
  try {
    const file = join(dir, "post.txt")
    writeFileSync(file, text)
    const { stdout } = await run("node", [X_CLI, "post", "--text-file", file], { timeout: 120000 })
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

  const bullets = parseBullets(await summarize(video, await transcript(video.id)))
  const head = headers(video.published)
  const posts = { en: composePost(head.en, bullets.en), zh: composePost(head.zh, bullets.zh) }
  if (values["dry-run"]) return console.log(`${posts.en}\n\n---\n\n${posts.zh}`)

  const done = (state[video.id] ??= {})
  for (const lang of ["en", "zh"]) {
    if (done[lang]) continue
    const { id, url } = await post(posts[lang])
    done[lang] = id
    saveState(state)
    log(`posted ${lang}: ${url}`)
  }
}

main().catch(async (error) => {
  const message = error instanceof Error ? error.message : String(error)
  console.error(`${new Date().toISOString()} FAILED: ${message}`)
  await run("osascript", ["-e", `display notification ${JSON.stringify(message.slice(0, 200))} with title "market-digest failed"`]).catch(() => {})
  process.exit(1)
})
