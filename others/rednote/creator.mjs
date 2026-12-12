#!/usr/bin/env node
import { readFileSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"
import { clickAt, clickNode, connect, elementWithText, ensureChrome, evaluate, pageTarget, pressKey, screenshot, setFiles, sleep, waitFor } from "../media/chrome.mjs"

const PORT = Number(process.env.REDNOTE_CHROME_PORT ?? 9335)
const PROFILE = process.env.REDNOTE_CHROME_PROFILE ?? join(homedir(), ".cache", "claude-chrome-rednote")
const HOST = "creator.xiaohongshu.com"
const PUBLISH = { images: `https://${HOST}/publish/publish?from=menu&target=image`, video: `https://${HOST}/publish/publish?from=menu&target=video` }
const NOTE_MANAGER = `https://${HOST}/new/note-manager`
const BEIJING = "Asia/Shanghai"

const SIGN_IN_REQUIRED = 3
const ELEMENT_MISSING = 5
const NOT_CONFIRMED = 6

const SELECTORS = {
  upload: "input.upload-input",
  coverUpload: ".cover-modal input.upload-input[accept*='image']",
  coverModal: ".cover-modal",
  coverThumb: ".cover .default",
  title: "input[placeholder='填写标题会有更多赞哦']",
  titleCount: ".count-tip",
  body: "div.tiptap.ProseMirror",
  scheduleLabel: ".custom-switch-text-content",
  scheduleSwitch: ".d-switch-indicator",
  scheduleInput: ".date-picker-container input.d-text",
  noteCard: ".note-card",
  submitHost: "xhs-publish-btn",
}
const ACCEPTS = { images: ".jpg", video: ".mp4" }

class Missing extends Error {}

const json = (value) => JSON.stringify(value)
const visibleText = (text) =>
  `[...document.querySelectorAll("*")].filter((e) => e.offsetParent !== null && e.children.length === 0 && (e.textContent || "").trim() === ${json(text)})`

async function centre(cdp, expression, what) {
  const found = await evaluate(cdp, `(() => { const e = ${expression}; if (!e) return false; e.scrollIntoView({ block: "center", behavior: "instant" }); return true })()`)
  if (!found) throw new Missing(what)
  await sleep(400)
  const box = await evaluate(cdp, `(() => { const e = ${expression}; if (!e) return null; const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] })()`)
  if (!box) throw new Missing(what)
  return box
}

async function click(cdp, expression, what) {
  const [x, y] = await centre(cdp, expression, what)
  await clickAt(cdp, x, y)
  await sleep(600)
}

async function need(cdp, expression, what, timeoutMs = 20000) {
  const found = await waitFor(cdp, expression, timeoutMs)
  if (!found) throw new Missing(what)
  return found
}

async function dismissTips(cdp) {
  for (let i = 0; i < 3; i++) {
    const tip = await evaluate(cdp, `${visibleText("我知道了")}.length > 0`)
    if (!tip) return
    await click(cdp, `${visibleText("我知道了")}[0]`, "the 我知道了 tip")
  }
}

async function typeInto(cdp, selector, text, what) {
  await need(cdp, `!!document.querySelector(${json(selector)})`, what)
  await evaluate(cdp, `document.querySelector(${json(selector)}).focus()`)
  await cdp.send("Input.insertText", { text })
}

async function open(cdp, url) {
  await cdp.send("Page.navigate", { url })
  await sleep(1500)
  return waitFor(
    cdp,
    `location.pathname.includes("/login") ? "sign-in"
      : document.querySelector(${json(SELECTORS.upload)}) || (location.pathname.includes("note-manager") && /笔记管理/.test(document.body.innerText)) ? "ready"
      : /扫码登录|短信登录|手机号登录/.test(document.body?.innerText ?? "") ? "sign-in" : ""`,
    30000,
  )
}

async function upload(cdp, job) {
  await need(cdp, `document.querySelector(${json(SELECTORS.upload)})?.accept.includes(${json(ACCEPTS[job.kind])})`, `the ${job.kind} upload input`)
  await setFiles(cdp, SELECTORS.upload, job.files)
  if (job.kind === "images") {
    await need(cdp, `!!document.querySelector(${json(SELECTORS.title)})`, "the title box after the upload", 60000)
    await need(cdp, `document.body.innerText.includes(${json(`${job.files.length}/18`)})`, `${job.files.length} uploaded images`, 60000)
    return
  }
  await need(cdp, `!!document.querySelector(${json(SELECTORS.title)}) && document.body.innerText.includes("重新上传")`, "the finished video upload", 15 * 60000)
}

async function cover(cdp, job) {
  if (job.kind !== "video" || !job.cover) return
  await dismissTips(cdp)
  const thumb = `document.querySelector(${json(SELECTORS.coverThumb)})`
  await need(cdp, `${thumb}?.getBoundingClientRect().height > 0`, "the video cover", 60000)
  const [x, y] = await centre(cdp, thumb, "the video cover")
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y })
  await sleep(500)
  await click(cdp, `${visibleText("编辑封面")}[0]`, "编辑封面")
  await need(cdp, `!!document.querySelector(${json(SELECTORS.coverModal)})`, "the cover editor")
  await need(cdp, `!!document.querySelector(${json(SELECTORS.coverUpload)})`, "the cover image input")
  await setFiles(cdp, SELECTORS.coverUpload, [job.cover])
  await sleep(4000)
  await click(cdp, `[...document.querySelectorAll(${json(`${SELECTORS.coverModal} button`)})].find((b) => b.innerText.trim() === "完成")`, "the cover editor's 完成 button")
  await need(cdp, `!document.querySelector(${json(SELECTORS.coverModal)}) || document.querySelector(${json(SELECTORS.coverModal)}).offsetParent === null`, "the cover editor closing", 30000)
}

async function caretToEnd(cdp) {
  await evaluate(
    cdp,
    `(() => { const body = document.querySelector(${json(SELECTORS.body)}); body.focus(); const selection = getSelection(); selection.selectAllChildren(body); selection.collapseToEnd() })()`,
  )
  await sleep(300)
}

async function topic(cdp, name, first) {
  await caretToEnd(cdp)
  await cdp.send("Input.insertText", { text: `${first ? "" : " "}#${name}` })
  const item = `[...document.querySelectorAll("*")].filter((e) => e.offsetParent !== null && e.children.length <= 4 && (e.innerText || "").split("\\n")[0].trim() === ${json(`#${name}`)} && /浏览/.test(e.innerText)).sort((a, b) => a.innerText.length - b.innerText.length)[0]`
  const offered = await waitFor(cdp, `!!${item}`, 6000)
  if (!offered) {
    await pressKey(cdp, "Escape")
    console.error(`topic #${name} is not a 小红书 topic; it stays as plain text`)
    return
  }
  await click(cdp, item, `the topic #${name}`)
}

async function checkBody(cdp, job) {
  const bare = (text) => text.replace(/\[话题\]#/g, "").replace(/\s+/g, "")
  const typed = bare(await evaluate(cdp, `document.querySelector(${json(SELECTORS.body)}).innerText`))
  const expected = bare(job.body) + job.topics.map((name) => `#${name}`).join("")
  if (typed !== expected) throw new Missing(`the body as written (the box holds ${json(typed)})`)
}

async function text(cdp, job) {
  await dismissTips(cdp)
  await typeInto(cdp, SELECTORS.title, job.title, "the title box")
  const typed = await evaluate(cdp, `document.querySelector(${json(SELECTORS.title)}).value`)
  if (typed !== job.title) throw new Missing(`the title as typed (the box holds ${json(typed)})`)
  await typeInto(cdp, SELECTORS.body, job.body, "the body box")
  if (job.topics.length) {
    await caretToEnd(cdp)
    await pressKey(cdp, "Enter")
  }
  for (const [index, name] of job.topics.entries()) await topic(cdp, name, index === 0)
  await pressKey(cdp, "Escape")
  await checkBody(cdp, job)
}

async function schedule(cdp, job) {
  const label = `[...document.querySelectorAll(${json(SELECTORS.scheduleLabel)})].find((e) => e.innerText.trim() === "定时发布")`
  await need(cdp, `!!${label}`, "the 定时发布 switch")
  const switchedOn = await evaluate(cdp, `!!document.querySelector(${json(SELECTORS.scheduleInput)})`)
  if (switchedOn !== Boolean(job.beijing)) {
    await click(cdp, `${label}.parentElement.querySelector(${json(SELECTORS.scheduleSwitch)})`, "the 定时发布 switch")
  }
  if (!job.beijing) {
    await need(cdp, `!document.querySelector(${json(SELECTORS.scheduleInput)})`, "the 定时发布 switch turned off")
    return
  }
  await need(cdp, `!!document.querySelector(${json(SELECTORS.scheduleInput)})`, "the 定时发布 time box")
  await click(cdp, `document.querySelector(${json(SELECTORS.scheduleInput)})`, "the 定时发布 time box")
  await evaluate(cdp, `document.querySelector(${json(SELECTORS.scheduleInput)}).select()`)
  await cdp.send("Input.insertText", { text: job.beijing })
  await pressKey(cdp, "Enter")
  await sleep(800)
  const value = await evaluate(cdp, `document.querySelector(${json(SELECTORS.scheduleInput)}).value`)
  if (value !== job.beijing) throw new Missing(`the 定时发布 time ${job.beijing} (the box holds ${json(value)})`)
  await pressKey(cdp, "Escape")
}

async function submit(cdp, job) {
  const label = job.beijing ? "定时发布" : "发布"
  const button = await elementWithText(cdp, SELECTORS.submitHost, label)
  if (!button) throw new Missing(`the ${label} button (with ${job.beijing ? "定时发布 on" : "定时发布 off"} the submit button must read ${label})`)
  await clickNode(cdp, button)
  await waitFor(cdp, `!location.href.includes("/publish/publish") || /发布成功|定时发布成功/.test(document.body.innerText)`, 30000)
}

function beijingVariants(beijing) {
  const [date, time] = beijing.split(" ")
  return [beijing, `${date.slice(5)} ${time}`, `${date.replace(/-/g, "/")} ${time}`]
}

const beijingLabel = (moment) => new Date(moment).toLocaleString("sv-SE", { timeZone: BEIJING }).slice(0, 16)

function publishTimes(job, submittedAt) {
  if (job.beijing) return beijingVariants(job.beijing)
  const minutes = Array.from({ length: 8 }, (_, i) => submittedAt + (i - 2) * 60000)
  return minutes.flatMap((moment) => beijingVariants(beijingLabel(moment)))
}

async function confirm(cdp, job, submittedAt) {
  if ((await open(cdp, NOTE_MANAGER)) !== "ready") return null
  await sleep(2500)
  return evaluate(
    cdp,
    `(() => {
      const cards = [...document.querySelectorAll(${json(SELECTORS.noteCard)})].map((c) => c.innerText.replace(/[\u2010-\u2015]/g, "-"))
      const times = ${json(publishTimes(job, submittedAt))}
      return cards.find((t) => t.includes(${json(job.title)}) && times.some((time) => t.includes(time))) ?? null
    })()`,
  )
}

async function run(cdp, job) {
  const state = await open(cdp, PUBLISH[job.kind])
  if (state === "sign-in") {
    console.error(`SIGN_IN_REQUIRED: sign in to 小红书 in the Chrome window that opened (profile ${PROFILE}), then rerun`)
    return SIGN_IN_REQUIRED
  }
  if (!state) throw new Missing("the publish page")
  await upload(cdp, job)
  await cover(cdp, job)
  await text(cdp, job)
  await schedule(cdp, job)
  if (job.dryRun) {
    await screenshot(cdp, join(job.folder, "creator-dry-run.png"))
    console.log(json({ status: "filled", beijing: job.beijing, screenshot: join(job.folder, "creator-dry-run.png") }))
    return 0
  }
  const submittedAt = Date.now()
  await submit(cdp, job)
  const card = await confirm(cdp, job, submittedAt)
  if (!card) {
    await screenshot(cdp, join(job.folder, "creator-not-confirmed.png"))
    console.error(`NOT_CONFIRMED: submitted, but no note titled ${json(job.title)} at ${job.beijing ?? beijingLabel(submittedAt)} Beijing time shows in 笔记管理; check by hand before trying again`)
    return NOT_CONFIRMED
  }
  console.log(json({ status: job.beijing ? "scheduled" : "published", beijing: job.beijing ?? beijingLabel(submittedAt), card }))
  return 0
}

async function main() {
  const job = JSON.parse(readFileSync(process.argv[2] === "-" || !process.argv[2] ? 0 : process.argv[2], "utf8"))
  await ensureChrome({ port: PORT, profile: PROFILE, url: PUBLISH[job.kind] })
  const cdp = connect((await pageTarget({ port: PORT, host: HOST, url: PUBLISH[job.kind] })).webSocketDebuggerUrl)
  await cdp.opened
  await cdp.send("Page.enable")
  cdp.on((msg) => {
    if (msg.method === "Page.javascriptDialogOpening") cdp.send("Page.handleJavaScriptDialog", { accept: true })
  })
  await cdp.send("Emulation.setTimezoneOverride", { timezoneId: BEIJING })
  try {
    return await run(cdp, job)
  } catch (error) {
    if (!(error instanceof Missing)) throw error
    const shot = await screenshot(cdp, join(job.folder, "creator-missing.png"))
    console.error(`ELEMENT_MISSING: could not find ${error.message} on the creator site; screenshot ${shot}`)
    return ELEMENT_MISSING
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
