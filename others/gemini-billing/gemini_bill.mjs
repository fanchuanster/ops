#!/usr/bin/env node
import { spawn } from "node:child_process"
import { mkdirSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"

const ACCOUNTS = {
  dong232026: { port: 9334, profile: join(homedir(), ".cache", "claude-chrome-gemini-dong232026") },
  wwwdddd3434: { port: 9333, profile: join(homedir(), ".cache", "claude-chrome-gemini") },
}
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

function parseAccounts(argv) {
  const i = argv.indexOf("--account")
  if (i === -1) return Object.keys(ACCOUNTS)
  const name = argv[i + 1]
  if (!Object.hasOwn(ACCOUNTS, name)) throw new Error(`--account must be one of: ${Object.keys(ACCOUNTS).join(", ")}`)
  return [name]
}

async function devtoolsUp(port) {
  try {
    const res = await fetch(`http://127.0.0.1:${port}/json/version`)
    return res.ok
  } catch {
    return false
  }
}

async function ensureChrome({ port, profile }) {
  if (await devtoolsUp(port)) return
  mkdirSync(profile, { recursive: true })
  spawn(CHROME, [`--user-data-dir=${profile}`, `--remote-debugging-port=${port}`, "--no-first-run", SPEND_URL], {
    detached: true,
    stdio: "ignore",
  }).unref()
  for (let i = 0; i < 30; i++) {
    await sleep(500)
    if (await devtoolsUp(port)) return
  }
  throw new Error("Chrome did not open its debugging port")
}

async function pageTarget(port) {
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
  const existing = targets.find((t) => t.type === "page" && t.url.includes("aistudio.google.com"))
  if (existing) return existing
  const res = await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(SPEND_URL)}`, { method: "PUT" })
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

function dayLabel(endMs) {
  return new Date(endMs - 1).toLocaleDateString("en-CA", { timeZone: TZ, weekday: "short", month: "short", day: "2-digit" })
}

function pick(text, re) {
  const m = text.match(re)
  return m ? m[1].trim() : null
}

async function report(name, days) {
  await ensureChrome(ACCOUNTS[name])
  const target = await pageTarget(ACCOUNTS[name].port)
  const cdp = connect(target.webSocketDebuggerUrl)
  await cdp.opened
  await cdp.send("Page.enable")
  await cdp.send("Runtime.enable")

  const { text, bodies } = await captureSpend(cdp)
  if (text === "login") {
    console.log(`LOGIN_REQUIRED: sign in as ${name} in its Chrome window, then rerun.`)
    cdp.close()
    return 3
  }
  if (!text) {
    cdp.close()
    throw new Error("Spend page did not load within 45s")
  }

  const account = pick(text, /([\w.+-]+@gmail\.com)/)
  if (account && account !== `${name}@gmail.com`) {
    cdp.close()
    throw new Error(`this Chrome profile is signed in as ${account}, not ${name}`)
  }
  const total = pick(text, /Total cost\s*\n\s*([^\n]+)/)
  const period = pick(text, /Your Total Cost\s*\n\s*([^\n]+)/)
  const cap = pick(text, /((?:CA|US)?\$[\d.,]+\s*\/\s*(?:CA|US)?\$[\d.,]+)/)
  const banner = pick(text, /(Prepay credits depleted[^\n]*)/)

  const all = dailyCosts(bodies)
  const recent = all.slice(-days)
  const recentSum = recent.reduce((s, d) => s + d.cost, 0)
  const allSum = all.reduce((s, d) => s + d.cost, 0)

  await cdp.send("Page.navigate", { url: USAGE_URL })
  const usage = (await waitForText(cdp, /Total input tokens\s*\n\s*\d[\s\S]*Total output tokens\s*\n\s*\d[\s\S]*Total requests\s*\n\s*\d/, 30000)) || ""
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
  return 0
}

async function main() {
  const argv = process.argv.slice(2)
  const days = parseDays(argv)
  const codes = []
  for (const name of parseAccounts(argv)) {
    console.log(`\n=== ${name} ===`)
    codes.push(
      await report(name, days).catch((err) => {
        console.error(`ERROR: ${err.message}`)
        return 1
      })
    )
  }
  process.exit(codes.find((c) => c === 1) ?? Math.max(...codes))
}

main().catch((err) => {
  console.error(`ERROR: ${err.message}`)
  process.exit(1)
})
