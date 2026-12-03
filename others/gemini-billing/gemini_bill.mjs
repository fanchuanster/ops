#!/usr/bin/env node
import { spawn } from "node:child_process"
import { mkdirSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"

const PORT = 9333
const PROFILE = join(homedir(), ".cache", "claude-chrome-gemini")
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
const SPEND_URL = "https://aistudio.google.com/spend"
const USAGE_URL = "https://aistudio.google.com/usage"
const TZ = "America/Los_Angeles"

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

function parseDays(argv) {
  const i = argv.indexOf("--days")
  if (i === -1) return 10
  const n = Number(argv[i + 1])
  if (!Number.isInteger(n) || n < 1 || n > 28) throw new Error("--days must be an integer from 1 to 28")
  return n
}

async function devtoolsUp() {
  try {
    const res = await fetch(`http://127.0.0.1:${PORT}/json/version`)
    return res.ok
  } catch {
    return false
  }
}

async function ensureChrome() {
  if (await devtoolsUp()) return
  mkdirSync(PROFILE, { recursive: true })
  spawn(CHROME, [`--user-data-dir=${PROFILE}`, `--remote-debugging-port=${PORT}`, "--no-first-run", SPEND_URL], {
    detached: true,
    stdio: "ignore",
  }).unref()
  for (let i = 0; i < 30; i++) {
    await sleep(500)
    if (await devtoolsUp()) return
  }
  throw new Error("Chrome did not open its debugging port")
}

async function pageTarget() {
  const targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()
  const existing = targets.find((t) => t.type === "page" && t.url.includes("aistudio.google.com"))
  if (existing) return existing
  const res = await fetch(`http://127.0.0.1:${PORT}/json/new?${encodeURIComponent(SPEND_URL)}`, { method: "PUT" })
  return res.json()
}

function connect(wsUrl) {
  const ws = new WebSocket(wsUrl)
  let seq = 0
  const pending = new Map()
  const listeners = []
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data)
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id)
      pending.delete(msg.id)
      if (msg.error) reject(new Error(msg.error.message))
      else resolve(msg.result)
      return
    }
    for (const fn of listeners) fn(msg)
  }
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      const id = ++seq
      pending.set(id, { resolve, reject })
      ws.send(JSON.stringify({ id, method, params }))
    })
  const opened = new Promise((resolve, reject) => {
    ws.onopen = resolve
    ws.onerror = reject
  })
  return { opened, send, on: (fn) => listeners.push(fn), close: () => ws.close() }
}

async function evaluate(cdp, expression) {
  const { result } = await cdp.send("Runtime.evaluate", { expression, returnByValue: true })
  return result.value
}

async function waitForText(cdp, pattern, timeoutMs) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    const href = await evaluate(cdp, "location.href")
    if (href.includes("accounts.google.com")) return "login"
    const text = await evaluate(cdp, "document.body ? document.body.innerText : ''")
    if (pattern.test(text)) return text
    await sleep(1000)
  }
  return null
}

async function captureSpend(cdp) {
  const sduiRequests = new Set()
  const bodies = []
  cdp.on(async (msg) => {
    if (msg.method === "Network.responseReceived" && msg.params.response.url.includes("BillingSduiService/GetSdui")) {
      sduiRequests.add(msg.params.requestId)
    }
    if (msg.method === "Network.loadingFinished" && sduiRequests.has(msg.params.requestId)) {
      try {
        const { body } = await cdp.send("Network.getResponseBody", { requestId: msg.params.requestId })
        bodies.push(body)
      } catch {
        return
      }
    }
  })
  await cdp.send("Network.enable")
  await cdp.send("Page.navigate", { url: SPEND_URL })
  const first = await waitForText(cdp, /Your Total Cost[\s\S]*Total cost\s*\n\s*\$/, 45000)
  if (first !== "login" && first) await waitForText(cdp, /\/\s*CA?\$[\d.,]+/, 8000)
  await sleep(2000)
  const text = first && first !== "login" ? await evaluate(cdp, "document.body.innerText") : first
  return { text, bodies }
}

function dailyCosts(bodies) {
  const costs = new Map()
  for (const body of bodies) {
    const tokens = body.match(/\b\d{13}\b|-?\d+\.\d+/g) ?? []
    for (let i = 0; i < tokens.length; i++) {
      if (!/^\d{13}$/.test(tokens[i])) continue
      if (costs.has(tokens[i])) continue
      const next = tokens[i + 1]
      costs.set(tokens[i], next && !/^\d{13}$/.test(next) ? Number(next) : 0)
    }
  }
  return [...costs.entries()].map(([ms, cost]) => ({ ms: Number(ms), cost })).sort((a, b) => a.ms - b.ms)
}

function dayLabel(ms) {
  return new Date(ms).toLocaleDateString("en-CA", { timeZone: TZ, weekday: "short", month: "short", day: "2-digit" })
}

function pick(text, re) {
  const m = text.match(re)
  return m ? m[1].trim() : null
}

async function main() {
  const days = parseDays(process.argv.slice(2))
  await ensureChrome()
  const target = await pageTarget()
  const cdp = connect(target.webSocketDebuggerUrl)
  await cdp.opened
  await cdp.send("Page.enable")
  await cdp.send("Runtime.enable")

  const { text, bodies } = await captureSpend(cdp)
  if (text === "login") {
    console.log("LOGIN_REQUIRED: sign in as wwwdddd3434 in the Chrome window that opened, then rerun.")
    cdp.close()
    process.exit(3)
  }
  if (!text) throw new Error("Spend page did not load within 45s")

  const account = pick(text, /([\w.+-]+@gmail\.com)/)
  const total = pick(text, /Total cost\s*\n\s*([^\n]+)/)
  const period = pick(text, /Your Total Cost\s*\n\s*([^\n]+)/)
  const cap = pick(text, /((?:CA|US)?\$[\d.,]+\s*\/\s*(?:CA|US)?\$[\d.,]+)/)
  const banner = pick(text, /(Prepay credits depleted[^\n]*)/)

  const all = dailyCosts(bodies)
  const cutoff = Date.now() - days * 86400000
  const recent = all.filter((d) => d.ms >= cutoff)
  const recentSum = recent.reduce((s, d) => s + d.cost, 0)
  const allSum = all.reduce((s, d) => s + d.cost, 0)

  await cdp.send("Page.navigate", { url: USAGE_URL })
  const usage = (await waitForText(cdp, /Total requests\s*\n\s*[\d,]+/, 30000)) || ""
  cdp.close()

  console.log(`Account: ${account ?? "unknown"}`)
  console.log(`28-day total (${period ?? "?"}): ${total ?? "?"}  [daily rows sum ${allSum.toFixed(2)}]`)
  if (cap) console.log(`Monthly spend cap: ${cap.replace(/\s+/g, " ")}`)
  if (banner) console.log(`WARNING: ${banner}`)
  console.log(`\nLast ${days} days (Pacific time):`)
  for (const d of recent) if (d.cost > 0) console.log(`  ${dayLabel(d.ms)}  ${d.cost.toFixed(2)}`)
  console.log(`  TOTAL        ${recentSum.toFixed(2)}`)
  if (usage) {
    const req = pick(usage, /Total requests\s*\n\s*([\d,]+)/)
    const inTok = pick(usage, /Total input tokens\s*\n\s*([^\n]+)/)
    const outTok = pick(usage, /Total output tokens\s*\n\s*([^\n]+)/)
    console.log(`\n28-day usage: ${req} requests, ${inTok} input tokens, ${outTok} output tokens`)
  }
  process.exit(0)
}

main().catch((err) => {
  console.error(`ERROR: ${err.message}`)
  process.exit(1)
})
