#!/usr/bin/env node
import { mkdirSync, readdirSync, renameSync, rmSync, writeFileSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"
import { connect, ensureChrome, evaluate, pageTarget, pressKey, sleep, waitFor } from "../media/chrome.mjs"

const PORT = 9334
const PROFILE = join(homedir(), ".cache", "claude-chrome-youtube")
const FREE_LICENSE = "YouTube Audio Library License"
const LOGIN_REQUIRED = 3
const NO_ACCESS = 4
const ROWS = "[...document.querySelectorAll('ytmus-library-row')].filter((r) => r.offsetParent !== null)"

function option(name) {
  const i = process.argv.indexOf(name)
  if (i === -1 || !process.argv[i + 1]) throw new Error(`usage: audiolib.mjs --channel <id> --music <dir>`)
  return process.argv[i + 1]
}

async function openStarred(cdp, url) {
  await cdp.send("Page.navigate", { url })
  const state = await waitFor(
    cdp,
    `location.href.includes("accounts.google.com") ? "login"
      : /don't have permission/.test(document.body?.innerText ?? "") ? "denied"
      : [...document.querySelectorAll("tp-yt-paper-tab")].some((t) => t.innerText.trim() === "Starred") ? "ready" : ""`,
    45000,
  )
  if (state === "login") return LOGIN_REQUIRED
  if (state === "denied") return NO_ACCESS
  if (!state) throw new Error("the Audio library did not load")
  await evaluate(cdp, `[...document.querySelectorAll("tp-yt-paper-tab")].find((t) => t.innerText.trim() === "Starred").click()`)
  await waitFor(cdp, `${ROWS}.length > 0 || /\\b0 of 0\\b|No starred/i.test(document.body.innerText)`, 15000)
  await sleep(1500)
  return 0
}

async function visibleTracks(cdp) {
  return evaluate(
    cdp,
    `${ROWS}.map((row) => {
      const cells = [...row.querySelectorAll(".cell-body")].map((c) => c.innerText.trim())
      return { title: cells[1], genre: cells[2], mood: cells[3], artist: cells[4], license: row.querySelector("#license")?.getAttribute("aria-label") ?? "" }
    })`,
  )
}

function owned(music, track) {
  const stem = `${track.title} - ${track.artist}.`.replace(/[\/\\:*?"<>|]/g, "_")
  for (const mood of readdirSync(music, { withFileTypes: true })) {
    if (!mood.isDirectory() || mood.name.startsWith(".")) continue
    const hit = readdirSync(join(music, mood.name)).find((name) => name.startsWith(stem) && !/\.(txt|json)$/.test(name))
    if (hit) return join(mood.name, hit)
  }
  return null
}

async function download(cdp, index, incoming) {
  let name = null
  let state = null
  cdp.on((msg) => {
    if (msg.method === "Browser.downloadWillBegin") name = msg.params.suggestedFilename
    if (msg.method === "Browser.downloadProgress" && msg.params.state !== "inProgress") state = msg.params.state
  })
  await cdp.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: incoming, eventsEnabled: true })
  await evaluate(cdp, `[...${ROWS}[${index}].querySelectorAll("*")].find((e) => e.children.length === 0 && e.innerText?.trim() === "Download").click()`)
  for (let i = 0; i < 120 && !state; i++) await sleep(1000)
  if (state !== "completed" || !name) throw new Error(`download ${state ?? "timed out"}`)
  return name
}

async function attribution(cdp, index) {
  await evaluate(cdp, `${ROWS}[${index}].querySelector("#license").click()`)
  const text = await waitFor(
    cdp,
    `[...document.querySelectorAll("#attribution-info")].find((e) => e.offsetParent !== null)?.innerText.trim() ?? ""`,
    8000,
  )
  await pressKey(cdp, "Escape")
  if (!text) throw new Error("no attribution text in the licence popup")
  return text
}

async function nextPage(cdp) {
  const moved = await evaluate(
    cdp,
    `(() => {
      const next = [...document.querySelectorAll("ytcp-icon-button")].find((b) => b.offsetParent !== null && b.getAttribute("aria-label") === "Navigate to the next page")
      if (!next || next.getAttribute("aria-disabled") === "true") return false
      next.click()
      return true
    })()`,
  )
  if (moved) await sleep(3000)
  return moved
}

async function sync(cdp, music) {
  const incoming = join(music, ".incoming")
  const counts = { downloaded: 0, kept: 0, failed: 0 }
  do {
    const tracks = await visibleTracks(cdp)
    for (const [index, track] of tracks.entries()) {
      const have = owned(music, track)
      if (have) {
        console.log(`have        ${have}`)
        counts.kept++
        continue
      }
      try {
        rmSync(incoming, { recursive: true, force: true })
        mkdirSync(incoming, { recursive: true })
        const name = await download(cdp, index, incoming)
        const mood = track.mood.toLowerCase()
        mkdirSync(join(music, mood), { recursive: true })
        renameSync(join(incoming, name), join(music, mood, name))
        let note = ""
        if (track.license !== FREE_LICENSE) {
          const credit = await attribution(cdp, index)
          writeFileSync(join(music, mood, name.replace(/\.[^.]+$/, ".txt")), `${credit}\n`)
          note = "  (attribution saved)"
        }
        console.log(`downloaded  ${mood}/${name}${note}`)
        counts.downloaded++
      } catch (error) {
        console.error(`failed      ${track.title} - ${track.artist}: ${error.message}`)
        counts.failed++
      }
    }
  } while (await nextPage(cdp))
  rmSync(incoming, { recursive: true, force: true })
  console.log(`${counts.downloaded} downloaded, ${counts.kept} already here, ${counts.failed} failed`)
  return counts.failed ? 1 : 0
}

async function main() {
  const channel = option("--channel")
  const music = option("--music")
  mkdirSync(music, { recursive: true })
  const url = `https://studio.youtube.com/channel/${channel}/music`
  await ensureChrome({ port: PORT, profile: PROFILE, url })
  const cdp = connect((await pageTarget({ port: PORT, host: "studio.youtube.com", url })).webSocketDebuggerUrl)
  await cdp.opened
  try {
    const opened = await openStarred(cdp, url)
    if (opened === LOGIN_REQUIRED) {
      console.error(`LOGIN_REQUIRED: sign in to the account that owns channel ${channel} in the Chrome window that opened, then rerun`)
      return LOGIN_REQUIRED
    }
    if (opened === NO_ACCESS) {
      console.error(`NO_ACCESS: the account signed in to ${PROFILE} cannot open channel ${channel}; switch account in that Chrome window, then rerun`)
      return NO_ACCESS
    }
    return await sync(cdp, music)
  } finally {
    cdp.close()
  }
}

main().then(
  (code) => process.exit(code),
  (error) => {
    console.error(error.message)
    process.exit(1)
  },
)
