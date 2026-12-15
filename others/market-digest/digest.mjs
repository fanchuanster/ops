import { TEXT_LIMIT, xLength } from "../x/post.mjs"

export const CHANNEL_ID = "UCOhck8oLoIwSJzmwYMXsSnQ"
export const CHANNEL_NAME = "小翠時政財經"
export const FRESH_HOURS = 30
export const MIN_BULLETS = 2

const decode = (s) =>
  s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&")

const tag = (xml, name) => {
  const m = xml.match(new RegExp(`<${name}[^>]*>([\\s\\S]*?)</${name}>`))
  return m ? decode(m[1]).trim() : ""
}

export function parseFeed(xml) {
  return [...xml.matchAll(/<entry>([\s\S]*?)<\/entry>/g)].map(([, entry]) => ({
    id: tag(entry, "yt:videoId"),
    title: tag(entry, "title"),
    published: tag(entry, "published"),
    description: tag(entry, "media:description"),
  }))
}

export function parseListing(stdout) {
  return stdout.split("\n").map((line) => line.split("\t")).filter(([id, ts, title]) => id && /^\d+$/.test(ts ?? "") && title)
    .map(([id, ts, ...title]) => ({ id, title: title.join("\t"), published: new Date(Number(ts) * 1000).toISOString(), description: "" }))
}

export function pickVideo(entries, posted, now = new Date()) {
  const [latest] = [...entries].sort((a, b) => b.published.localeCompare(a.published))
  if (!latest) return { skip: "the feed has no videos" }
  const done = posted[latest.id]
  if (done?.en && done?.zh) return { skip: `latest video ${latest.id} is already posted` }
  const ageHours = (now - new Date(latest.published)) / 3_600_000
  if (ageHours > FRESH_HOURS) return { skip: `latest video ${latest.id} is ${Math.round(ageHours)}h old; no new video yet` }
  return { video: latest }
}

export function vttText(vtt) {
  const lines = vtt
    .split("\n")
    .map((line) => line.replace(/<[^>]+>/g, "").trim())
    .filter((line) => line && !line.includes("-->") && !/^(WEBVTT|Kind:|Language:|NOTE)/.test(line) && !/^\d+$/.test(line))
  return lines.filter((line, i) => line !== lines[i - 1]).join("\n")
}

export function torontoDate(iso) {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Toronto", year: "numeric", month: "numeric", day: "numeric" })
    .formatToParts(new Date(iso))
  const get = (type) => Number(parts.find((p) => p.type === type).value)
  return { year: get("year"), month: get("month"), day: get("day") }
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

export function headers(iso) {
  const { month, day } = torontoDate(iso)
  return {
    en: `📈 Markets, ${MONTHS[month - 1]} ${day} (via ${CHANNEL_NAME}):`,
    zh: `📈 ${month}月${day}日财经要点`,
  }
}

export function summaryPrompt(video, transcript) {
  return `Below is the Chinese transcript of today's episode of the YouTube show ${CHANNEL_NAME}, titled "${video.title}".

Pick the most important topics about the economy, central banks, interest rates, companies or stock markets, ranked by importance. Leave out politics, social news, jokes, ads and channel promotion. State each point directly, never attributed to the host, the show or a speaker (no "主持人", "the host says"); never give investment advice.

Each bullet must be clear to a reader who has not watched the show: say what happened and why it matters, in plain words. No unexplained jargon or abbreviations, no bare numbers without saying what they measure. Fewer clear bullets beat many cryptic ones.

Reply with JSON only, no code fence, in this shape:
{"en": ["bullet", ...], "zh": ["要点", ...]}

- "en": English, 2 to 4 bullets, each at most 110 characters.
- "zh": the same topics in Simplified Chinese, each at most 45 characters.
- Most important first. No bullet symbols, no numbering, no hashtags.

Transcript:
${transcript}`
}

const MARKER = /^[\s•\-*\d.、]+/
const ATTRIBUTION = /^(?:主持人|节目|小翠)(?:认为|称|表示|指出|说)?[，,:：\s]*|^(?:the )?host(?: says| thinks| argues| believes| notes)?(?: that)?[:,\s]*/i

export const withoutAttribution = (bullet) => {
  const text = String(bullet).replace(MARKER, "").replace(ATTRIBUTION, "").trim()
  return text && text[0].toUpperCase() + text.slice(1)
}

export function parseBullets(output) {
  const start = output.indexOf("{")
  const end = output.lastIndexOf("}")
  if (start < 0 || end < start) throw new Error(`summary is not JSON: ${output.slice(0, 200)}`)
  const parsed = JSON.parse(output.slice(start, end + 1))
  const clean = (list) => (Array.isArray(list) ? list : []).map(withoutAttribution).filter(Boolean)
  const bullets = { en: clean(parsed.en), zh: clean(parsed.zh) }
  for (const lang of ["en", "zh"]) {
    if (bullets[lang].length < MIN_BULLETS) throw new Error(`summary has fewer than ${MIN_BULLETS} ${lang} bullets`)
  }
  return bullets
}

export function composePost(header, bullets, limit = TEXT_LIMIT) {
  for (let n = bullets.length; n >= MIN_BULLETS; n--) {
    const text = [header, ...bullets.slice(0, n).map((b) => `• ${b}`)].join("\n")
    if (xLength(text) <= limit) return text
  }
  throw new Error(`even ${MIN_BULLETS} bullets don't fit in ${limit}: ${bullets.slice(0, MIN_BULLETS).join(" / ")}`)
}
