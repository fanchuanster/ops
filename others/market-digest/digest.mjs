import { TEXT_LIMIT, xLength } from "../x/post.mjs"

export const CHANNELS = [
  { id: "UCOhck8oLoIwSJzmwYMXsSnQ", name: "小翠時政財經", emoji: "📺", label: { en: "rundown", zh: "节目要点" } },
  { id: "UCeAMIRsask6nmeUNYa4XZxw", name: "天亮論政", episode: /天亮論政第\s*(\d+)\s*集/, emoji: "🌙", label: { en: "evening rundown", zh: "晚间要点" } },
]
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

export function threadDone(entry, lang) {
  const thread = entry?.[lang]
  if (typeof thread === "string") return true
  return Boolean(thread?.posts?.length) && thread.ids.length === thread.posts.length
}

export function channelVideos(channel, entries) {
  if (!channel.episode) return entries.map((entry) => ({ ...entry, key: entry.id }))
  return entries.flatMap((entry) => {
    const m = entry.title.match(channel.episode)
    return m ? [{ ...entry, key: `${channel.id}:${m[1]}` }] : []
  })
}

export function pickVideo(entries, posted, now = new Date(), stillLive = new Set()) {
  const [latest] = entries.filter((entry) => !stillLive.has(entry.id)).sort((a, b) => b.published.localeCompare(a.published))
  if (!latest) return { skip: "the feed has no episodes" }
  const entry = posted[latest.key]
  if (entry?.skipped) return { skip: `latest video ${latest.id} was skipped: ${entry.skipped}` }
  if (threadDone(entry, "en") && threadDone(entry, "zh")) return { skip: `latest video ${latest.id} is already posted` }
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

export function headers(iso, channel) {
  const { month, day } = torontoDate(iso)
  return {
    en: `${channel.emoji} ${MONTHS[month - 1]} ${day} ${channel.label.en}:`,
    zh: `${channel.emoji} ${month}月${day}日${channel.label.zh}`,
  }
}

export const promptTitle = (channel, title) =>
  (channel.episode ? title.replace(new RegExp(`[(（]?[^()（）]*${channel.episode.source}[^()（）]*[)）]?`), "") : title).trim()

export function summaryPrompt(channel, video, transcript) {
  return `Below is the Chinese transcript of today's episode of a YouTube show, titled "${promptTitle(channel, video.title)}".

Turn every distinct point the episode makes into a bullet: the economy and markets, companies and technology, politics and society, whatever the show covers. Typically 5 to 12 bullets; merge repeats, but don't drop a point because it is small. Leave out only ads and channel promotion. State each point directly, never attributed to the host, the show or a speaker (no "主持人", "the host says"), and never name the show, its channel or its host; never give investment advice.

Each bullet must be clear to a reader who has not watched the show: say what happened and why it matters, in plain words. No unexplained jargon or abbreviations, no bare numbers without saying what they measure. Fewer clear bullets beat many cryptic ones.

Make the bullets fun to read: witty, playful, with a vivid metaphor where one fits (a central bank pumping the brakes and the gas at once, a stock taking the elevator down). The joke rides on the facts, never replaces them, and the reader still learns what happened. Never joke about a death, a crime or anyone's suffering: report those plainly.

Stay clear of Chinese politics entirely: never mention Xi Jinping or any other Chinese leader, the Communist Party, Taiwan, Hong Kong, Tibet or Xinjiang, and never joke about China or Chinese people. If a market topic is tied up with Chinese politics, report only its market side, plainly, or skip it.

Reply with JSON only, no code fence, in this shape:
{"en": ["bullet", ...], "zh": ["要点", ...]}

- "en": English, one bullet per point, each at most 110 characters.
- "zh": the same points in Simplified Chinese, each at most 45 characters.
- In the order the show covers them. No bullet symbols, no numbering, no hashtags.

Transcript:
${transcript}`
}

const MARKER = /^\s*(?:[•\-*]\s*|\d+(?:[.)]\s+|、\s*))*/
const ATTRIBUTION = /^(?:主持人|节目|小翠|章天亮)(?:认为|称|表示|指出|说)?[，,:：\s]*|^(?:the )?host\b(?: says| thinks| argues| believes| notes)?(?: that)?[:,\s]*/i

const OFF_LIMITS = /习近平|習近平|习主席|習主席|总书记|總書記|中共|共产党|共產黨|包子|小熊维尼|小熊維尼|\bXi\b(?!['’]an)|Jinping|\bCCP\b|Communist Party|Winnie/i

export const offLimits = (bullet) => OFF_LIMITS.test(bullet)

const SOURCE = /小翠|時政財經|时政财经|章天亮|天亮論政|天亮论政|Xiao ?cui|Tian ?liang/i

export const namesSource = (bullet) => SOURCE.test(bullet)

export const withoutAttribution = (bullet) => {
  const text = String(bullet).replace(MARKER, "").replace(ATTRIBUTION, "").trim()
  return text && text[0].toUpperCase() + text.slice(1)
}

export function parseBullets(output) {
  const start = output.indexOf("{")
  const end = output.lastIndexOf("}")
  if (start < 0 || end < start) throw new Error(`summary is not JSON: ${output.slice(0, 200)}`)
  const parsed = JSON.parse(output.slice(start, end + 1))
  const clean = (list) => (Array.isArray(list) ? list : []).map(withoutAttribution).filter((b) => b && !offLimits(b) && !namesSource(b))
  return { en: clean(parsed.en), zh: clean(parsed.zh) }
}

export function tooFewBullets(bullets) {
  const short = ["en", "zh"].find((lang) => bullets[lang].length < MIN_BULLETS)
  return short ? `fewer than ${MIN_BULLETS} ${short} bullets survived the rules` : null
}

export function fitBullets(header, bullets, limit = TEXT_LIMIT) {
  const fits = (b) => xLength(`${header}\n• ${b}`) <= limit
  return { kept: bullets.filter(fits), dropped: bullets.filter((b) => !fits(b)) }
}

export function composeThread(header, bullets, limit = TEXT_LIMIT) {
  const posts = [[header]]
  for (const line of bullets.map((b) => `• ${b}`)) {
    const current = posts.at(-1)
    if (xLength([...current, line].join("\n")) <= limit) {
      current.push(line)
      continue
    }
    if (xLength(line) > limit || posts.length === 1 && current.length === 1) throw new Error(`a bullet doesn't fit in one post of ${limit}: ${line}`)
    posts.push([line])
  }
  return posts.map((lines) => lines.join("\n"))
}
