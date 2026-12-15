import assert from "node:assert/strict"
import { describe, it } from "node:test"
import { xLength } from "../x/post.mjs"
import { composePost, headers, parseBullets, parseFeed, parseListing, pickVideo, vttText } from "./digest.mjs"

const FEED = `<feed><entry>
  <yt:videoId>new1</yt:videoId><title>今日 &amp; 美股</title><published>2026-12-14T14:31:20+00:00</published>
  <media:group><media:description>00:00 宏观</media:description></media:group>
</entry><entry>
  <yt:videoId>old1</yt:videoId><title>上週</title><published>2026-12-11T14:37:40+00:00</published>
</entry></feed>`

describe("feed", () => {
  it("reads id, title, time and description", () => {
    const [first, second] = parseFeed(FEED)
    assert.deepEqual(first, { id: "new1", title: "今日 & 美股", published: "2026-12-14T14:31:20+00:00", description: "00:00 宏观" })
    assert.equal(second.id, "old1")
  })
})

describe("Live tab listing", () => {
  it("reads id, start time and title, and skips members-only errors", () => {
    const out = "SCADSgMhWOM\t1797258680\t🔴【每日要聞】英偉達\nERROR: members-only\n"
    assert.deepEqual(parseListing(out), [{ id: "SCADSgMhWOM", title: "🔴【每日要聞】英偉達", published: "2026-12-14T14:31:20.000Z", description: "" }])
  })
})

describe("picking the video", () => {
  const entries = parseFeed(FEED)
  const at = (iso) => new Date(iso)

  it("takes the newest video of the day", () => {
    assert.equal(pickVideo(entries, {}, at("2026-12-14T16:00:00Z")).video.id, "new1")
  })

  it("skips a video already posted in both languages", () => {
    assert.match(pickVideo(entries, { new1: { en: "1", zh: "2" } }, at("2026-12-14T16:00:00Z")).skip, /already posted/)
  })

  it("finishes a video posted in one language only", () => {
    assert.equal(pickVideo(entries, { new1: { en: "1" } }, at("2026-12-14T16:00:00Z")).video.id, "new1")
  })

  it("posts nothing on a day without a new video", () => {
    assert.match(pickVideo(entries, {}, at("2026-12-16T16:00:00Z")).skip, /no new video yet/)
  })
})

describe("subtitles", () => {
  it("keeps only the spoken lines, without repeats", () => {
    const vtt = "WEBVTT\nKind: captions\nLanguage: zh\n\n00:00:01.966 --> 00:00:04.766\n大家好\n\n00:00:04.866 --> 00:00:08.099\n<c>大家好</c>\n\n00:00:08.100 --> 00:00:10.333\n美聯儲加息\n"
    assert.equal(vttText(vtt), "大家好\n美聯儲加息")
  })
})

describe("posts", () => {
  it("dates the headers in Toronto time", () => {
    assert.deepEqual(headers("2026-12-15T03:00:00Z"), {
      en: "📈 Markets, Dec 14 (via 小翠時政財經):",
      zh: "📈 12月14日财经要点",
    })
  })

  it("reads bullets from the summary and strips their markers", () => {
    const out = 'Here:\n{"en": ["• Fed hikes 25bp", "2. Nvidia falls"], "zh": ["美联储加息", "英伟达下跌"]}'
    assert.deepEqual(parseBullets(out), { en: ["Fed hikes 25bp", "Nvidia falls"], zh: ["美联储加息", "英伟达下跌"] })
  })

  it("never credits the host", () => {
    const out = '{"en": ["Host: Wall St squeezes Nvidia", "The host argues that rates stay high"], "zh": ["主持人认为华尔街想压制英伟达", "主持人：利率维持高位"]}'
    assert.deepEqual(parseBullets(out), { en: ["Wall St squeezes Nvidia", "Rates stay high"], zh: ["华尔街想压制英伟达", "利率维持高位"] })
  })

  it("refuses a summary with too few bullets", () => {
    assert.throws(() => parseBullets('{"en": ["one"], "zh": ["一", "二"]}'), /fewer than 2 en bullets/)
  })

  it("drops the last bullets until the post fits", () => {
    const bullets = Array.from({ length: 5 }, (_, i) => `${i} ${"好".repeat(30)}`)
    const text = composePost("📈 头", bullets)
    assert.ok(xLength(text) <= 280)
    assert.equal(text.split("\n").length, 1 + 4)
  })

  it("fails rather than post a single bullet", () => {
    assert.throws(() => composePost("头", ["好".repeat(100), "好".repeat(100)]), /don't fit/)
  })
})
