import assert from "node:assert/strict"
import { describe, it } from "node:test"
import { xLength } from "../x/post.mjs"
import { CHANNELS, channelVideos, promptTitle, summaryPrompt, composeThread, fitBullets, headers, offLimits, parseBullets, parseFeed, parseListing, pickVideo, threadDone, tooFewBullets, vttText } from "./digest.mjs"

const [XIAOCUI, TIANLIANG] = CHANNELS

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
  const entries = channelVideos(XIAOCUI, parseFeed(FEED))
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

  it("finishes a thread cut short by a failure", () => {
    const posted = { new1: { en: { posts: ["a", "b"], ids: ["1", "2"] }, zh: { posts: ["甲", "乙"], ids: ["3"] } } }
    assert.equal(pickVideo(entries, posted, at("2026-12-14T16:00:00Z")).video.id, "new1")
  })

  it("counts an old single post id as a finished thread", () => {
    assert.equal(threadDone({ en: "1" }, "en"), true)
    assert.equal(threadDone({ en: { posts: ["a"], ids: [] } }, "en"), false)
  })

  it("posts nothing on a day without a new video", () => {
    assert.match(pickVideo(entries, {}, at("2026-12-16T16:00:00Z")).skip, /no new video yet/)
  })

  it("passes over a stream still live or upcoming to the finished one before it", () => {
    const upcoming = [{ id: "next", key: "next", title: "", published: "2026-12-14T20:00:00Z" }, ...entries]
    assert.equal(pickVideo(upcoming, {}, at("2026-12-14T21:00:00Z"), new Set(["next"])).video.id, "new1")
  })

  it("never retries a video whose summary was skipped", () => {
    assert.match(pickVideo(entries, { new1: { skipped: "too few" } }, at("2026-12-14T16:00:00Z")).skip, /was skipped/)
  })
})

describe("a show with numbered episodes", () => {
  const uploads = [
    { id: "short1", title: "花23萬買工作？#天亮論政", published: "2026-12-20T14:15:00Z" },
    { id: "clip1", title: "盧特尼克國會舌戰群儒【每日直播精華｜天亮論政】", published: "2026-12-20T12:00:00Z" },
    { id: "stream1", title: "黃仁勳焦頭爛額(天亮論政第2199集 20261220)", published: "2026-12-20T02:06:00Z" },
    { id: "reup1", title: "黃仁勳焦頭爛額(天亮論政第2199集20261220)", published: "2026-12-20T03:10:00Z" },
  ]

  it("keeps only the full episodes, not shorts or clips", () => {
    assert.deepEqual(channelVideos(TIANLIANG, uploads).map((v) => v.id), ["stream1", "reup1"])
  })

  it("posts an episode once, even when it is uploaded twice", () => {
    const videos = channelVideos(TIANLIANG, uploads)
    const posted = { [videos[0].key]: { en: "1", zh: "2" } }
    assert.match(pickVideo(videos, posted, new Date("2026-12-20T05:00:00Z")).skip, /already posted/)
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
    assert.deepEqual(headers("2026-12-15T03:00:00Z", XIAOCUI), {
      en: "📺 Dec 14 rundown:",
      zh: "📺 12月14日节目要点",
    })
  })

  it("marks the evening show apart from the morning one", () => {
    assert.deepEqual(headers("2026-12-21T02:06:00Z", TIANLIANG), {
      en: "🌙 Dec 20 evening rundown:",
      zh: "🌙 12月20日晚间要点",
    })
  })

  it("reads bullets from the summary and strips their markers", () => {
    const out = 'Here:\n{"en": ["• Fed hikes 25bp", "2. Nvidia falls"], "zh": ["美联储加息", "英伟达下跌"]}'
    assert.deepEqual(parseBullets(out), { en: ["Fed hikes 25bp", "Nvidia falls"], zh: ["美联储加息", "英伟达下跌"] })
  })

  it("drops any bullet that names either show in English", () => {
    const out = '{"en": ["Zhang Tianliang says chips rise", "Xiaocui notes gold", "Fed hikes", "Oil slips"], "zh": ["美联储加息", "油价下跌"]}'
    assert.deepEqual(parseBullets(out).en, ["Fed hikes", "Oil slips"])
  })

  it("never tells Claude the show's name", () => {
    const video = { title: "黃仁勳焦頭爛額之際，黃樂現身上海(天亮論政第2199集 20261220)" }
    assert.equal(promptTitle(TIANLIANG, video.title), "黃仁勳焦頭爛額之際，黃樂現身上海")
    assert.doesNotMatch(summaryPrompt(TIANLIANG, video, "字幕"), /天亮論政|章天亮/)
    assert.doesNotMatch(summaryPrompt(XIAOCUI, { title: "美股收盤" }, "字幕"), /小翠|時政財經/)
  })

  it("keeps a number that starts a bullet", () => {
    const out = '{"en": ["1. 3.5% inflation sticks", "2023 lithium auctions soar"], "zh": ["1、2023年8月锂矿拍卖", "40万元一吨"]}'
    assert.deepEqual(parseBullets(out), { en: ["3.5% inflation sticks", "2023 lithium auctions soar"], zh: ["2023年8月锂矿拍卖", "40万元一吨"] })
  })

  it("keeps a bullet that starts with a word like Hostile", () => {
    const out = '{"en": ["Hostile takeover bid lifts shares", "Hostage talks stall oil"], "zh": ["一", "二"]}'
    assert.deepEqual(parseBullets(out).en, ["Hostile takeover bid lifts shares", "Hostage talks stall oil"])
  })

  it("never credits the host", () => {
    const out = '{"en": ["Host: Wall St squeezes Nvidia", "The host argues that rates stay high"], "zh": ["主持人认为华尔街想压制英伟达", "主持人：利率维持高位"]}'
    assert.deepEqual(parseBullets(out), { en: ["Wall St squeezes Nvidia", "Rates stay high"], zh: ["华尔街想压制英伟达", "利率维持高位"] })
  })

  it("drops any bullet that touches Chinese leaders or the Party", () => {
    const out = '{"en": ["Xi Jinping meets bankers", "Fed hikes", "Oil slips", "CCP sets targets"], "zh": ["习近平讲话", "美联储加息", "油价下跌"]}'
    assert.deepEqual(parseBullets(out), { en: ["Fed hikes", "Oil slips"], zh: ["美联储加息", "油价下跌"] })
  })

  it("drops any bullet that names the source show", () => {
    const out = '{"en": ["小翠時政財經 says buy", "Fed hikes", "Oil slips"], "zh": ["据小翠時政財經报道金价新高", "美联储加息", "油价下跌"]}'
    assert.deepEqual(parseBullets(out), { en: ["Fed hikes", "Oil slips"], zh: ["美联储加息", "油价下跌"] })
  })

  it("strips the evening host's attribution and drops any bullet naming the show", () => {
    const out = '{"en": ["Fed hikes", "Oil slips"], "zh": ["章天亮认为芯片要涨", "天亮論政独家", "据章天亮报道油价下跌"]}'
    assert.deepEqual(parseBullets(out).zh, ["芯片要涨"])
  })

  it("keeps a bullet about the city of Xi'an", () => {
    assert.equal(offLimits("Xi'an factory output rises"), false)
  })

  it("flags a summary left with too few bullets", () => {
    assert.match(tooFewBullets(parseBullets('{"en": ["one"], "zh": ["一", "二"]}')), /fewer than 2 en bullets/)
    assert.equal(tooFewBullets(parseBullets('{"en": ["one", "two"], "zh": ["一", "二"]}')), null)
  })

  it("keeps every bullet, spilling into replies, each post within 280", () => {
    const bullets = Array.from({ length: 9 }, (_, i) => `${i} ${"好".repeat(40)}`)
    const posts = composeThread("📺 头", bullets)
    assert.ok(posts.length > 1)
    assert.ok(posts.every((p) => xLength(p) <= 280))
    assert.ok(posts[0].startsWith("📺 头\n• 0 "))
    assert.equal(posts.join("\n").split("• ").length - 1, 9)
  })

  it("puts everything in one post when it fits", () => {
    assert.deepEqual(composeThread("Head", ["a", "b"]), ["Head\n• a\n• b"])
  })

  it("drops a bullet too long for one post and keeps the rest", () => {
    const long = "word ".repeat(60).trim()
    assert.deepEqual(fitBullets("📺 Dec 21 rundown:", ["Fed hikes", long, "Oil slips"]), { kept: ["Fed hikes", "Oil slips"], dropped: [long] })
  })

  it("drops a bullet that fits alone but not under the header", () => {
    const edge = "好".repeat(138)
    assert.deepEqual(fitBullets("📺 12月21日节目要点", [edge]).dropped, [edge])
  })

  it("fails rather than cut a bullet that can't fit in a post", () => {
    assert.throws(() => composeThread("头", ["好".repeat(150)]), /doesn't fit/)
  })
})
