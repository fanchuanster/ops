import { spawn } from "node:child_process"
import { mkdirSync, writeFileSync } from "node:fs"

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

async function devtoolsUp(port) {
  try {
    return (await fetch(`http://127.0.0.1:${port}/json/version`)).ok
  } catch {
    return false
  }
}

export async function ensureChrome({ port, profile, url }) {
  if (await devtoolsUp(port)) return
  mkdirSync(profile, { recursive: true })
  spawn(CHROME, [`--user-data-dir=${profile}`, `--remote-debugging-port=${port}`, "--no-first-run", url], {
    detached: true,
    stdio: "ignore",
  }).unref()
  for (let i = 0; i < 30; i++) {
    await sleep(500)
    if (await devtoolsUp(port)) return
  }
  throw new Error("Chrome did not open its debugging port")
}

export async function pageTarget({ port, host, url }) {
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
  const existing = targets.find((t) => t.type === "page" && t.url.includes(host))
  if (existing) return existing
  return (await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(url)}`, { method: "PUT" })).json()
}

export function connect(wsUrl) {
  const ws = new WebSocket(wsUrl)
  let seq = 0
  const pending = new Map()
  const listeners = []
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data)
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

export async function evaluate(cdp, expression) {
  const { result, exceptionDetails } = await cdp.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text)
  return result.value
}

export async function waitFor(cdp, expression, timeoutMs) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    const value = await evaluate(cdp, expression)
    if (value) return value
    await sleep(500)
  }
  return null
}

const KEY_CODES = { Escape: 27, Enter: 13, Backspace: 8 }

export async function pressKey(cdp, key, modifiers = 0) {
  const code = key.length === 1 ? `Key${key.toUpperCase()}` : key
  const windowsVirtualKeyCode = KEY_CODES[key] ?? key.toUpperCase().charCodeAt(0)
  await cdp.send("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode, modifiers })
  await cdp.send("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode, modifiers })
}

export async function clickAt(cdp, x, y) {
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y })
  for (const type of ["mousePressed", "mouseReleased"]) {
    await cdp.send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 })
  }
}

export async function setFiles(cdp, selector, files) {
  const { root } = await cdp.send("DOM.getDocument", { depth: -1, pierce: true })
  const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector })
  if (!nodeId) return false
  await cdp.send("DOM.setFileInputFiles", { nodeId, files })
  return true
}

export async function screenshot(cdp, path) {
  const { data } = await cdp.send("Page.captureScreenshot", { format: "png" })
  writeFileSync(path, Buffer.from(data, "base64"))
  return path
}

export async function elementWithText(cdp, hostName, text) {
  const { root } = await cdp.send("DOM.getDocument", { depth: -1, pierce: true })
  let found = null
  const walk = (node, inside) => {
    if (found) return
    const within = inside || node.localName === hostName
    if (within && node.nodeType === 3 && node.nodeValue.trim() === text) found = node.parentId
    for (const child of [...(node.children ?? []), ...(node.shadowRoots ?? [])]) walk(child, within)
  }
  walk(root, false)
  return found
}

export async function clickNode(cdp, nodeId) {
  await cdp.send("DOM.scrollIntoViewIfNeeded", { nodeId })
  await sleep(300)
  const { model } = await cdp.send("DOM.getBoxModel", { nodeId })
  const [x1, y1, , , x3, y3] = model.border
  await clickAt(cdp, (x1 + x3) / 2, (y1 + y3) / 2)
}
