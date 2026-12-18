import assert from "node:assert/strict"
import { mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { describe, it } from "node:test"
import { client } from "./api.mjs"
import { credentials, missingKeys, oauthHeader, parseEnvFile, postProblems, xFit, xLength } from "./post.mjs"

const CREDS = { key: "k", secret: "s", token: "t", tokenSecret: "ts" }
const json = (status, body) => new Response(JSON.stringify(body), { status })

const recorder = (respond) => {
  const calls = []
  const fetchFn = async (url, init = {}) => {
    calls.push({ url, ...init })
    return respond(url, init)
  }
  return { calls, fetchFn }
}

describe("oauth", () => {
  it("signs X's documented example", () => {
    const header = oauthHeader(
      "POST",
      "https://api.twitter.com/1.1/statuses/update.json?include_entities=true",
      { status: "Hello Ladies + Gentlemen, a signed OAuth request!" },
      {
        key: "xvz1evFS4wEEPTGEFPHBog",
        secret: "kAcSOqF21Fu85e7zjz7ZN2U4ZRhfV3WpwPAoE3Z7kBw",
        token: "370773112-GmHxMAgYyLbNEtIKZeRNFsMKPR9EyMZeS9weJAEb",
        tokenSecret: "LswwdoUaIvS8ltyTt5jkRh4J50vUPVVHtR2YPi5kE",
      },
      "kYjzVBB8Y0ZFabxSWbWovY3uYSQ2pTgmZeNu2VS4cg",
      "1318622958"
    )
    assert.ok(header.includes(`oauth_signature="${encodeURIComponent("hCtSmYh+iHYCEqBWrE7C7hYmtUk=")}"`))
  })

  it("names every missing key", () => {
    const env = { X_API_KEY: "a", X_API_SECRET: "b", X_ACCESS_TOKEN: "", X_ACCESS_TOKEN_SECRET: "d" }
    assert.deepEqual(missingKeys(env), ["X_ACCESS_TOKEN"])
    assert.deepEqual(credentials(env), { key: "a", secret: "b", token: "", tokenSecret: "d" })
  })

  it("reads a keys file with comments and quotes", () => {
    assert.deepEqual(parseEnvFile("# keys\nX_API_KEY=abc\nX_API_SECRET=\"q=1\"\n\n"), { X_API_KEY: "abc", X_API_SECRET: "q=1" })
  })
})

describe("length as X counts it", () => {
  it("counts a link as 23 and wide characters as 2", () => {
    assert.equal(xLength(`ab https://example.com/${"x".repeat(80)}`), 3 + 23)
    assert.equal(xLength("好😀é"), 5)
  })

  it("counts a link as 23, with or without http", () => {
    assert.equal(xLength("fizz.ca"), 23)
    assert.equal(xLength("see https://fizz.ca/en/invite-friends now"), 23 + 8)
    assert.equal(xLength("uber.com/invite/abc"), 23)
    assert.equal(xLength("e.g. 1.5 km"), 11)
  })

  it("counts an emoji sequence as 2", () => {
    assert.equal(xLength("👨‍👩‍👧"), 2)
    assert.equal(xLength("🇨🇦"), 2)
    assert.equal(xLength("❤️"), 2)
  })

  it("cuts Chinese text to fit, counting each character as two", () => {
    const text = xFit("好".repeat(300))
    assert.ok(xLength(text) <= 280 && xLength(text) > 270)
    assert.ok(text.endsWith("…"))
  })
})

describe("post problems", () => {
  it("refuses an empty post, too much text and a fifth photo", () => {
    assert.deepEqual(postProblems(" ", []), ["X needs text or a photo"])
    assert.match(postProblems("a".repeat(281), [])[0], /280 characters; this is 281/)
    assert.match(postProblems("hi", ["1", "2", "3", "4", "5"])[0], /4 photos/)
    assert.deepEqual(postProblems("", ["a.jpg"]), [])
  })
})

describe("api", () => {
  it("creates a post with its photos", async () => {
    const { calls, fetchFn } = recorder(() => json(201, { data: { id: "1880" } }))
    assert.equal(await client(CREDS, fetchFn).createPost("hi", ["m1"]), "1880")
    assert.equal(calls[0].url, "https://api.x.com/2/tweets")
    assert.deepEqual(JSON.parse(calls[0].body), { text: "hi", media: { media_ids: ["m1"] } })
    assert.match(calls[0].headers.Authorization, /^OAuth /)
  })

  it("sends no media field without photos", async () => {
    const { calls, fetchFn } = recorder(() => json(201, { data: { id: "1" } }))
    await client(CREDS, fetchFn).createPost("hi", [])
    assert.deepEqual(JSON.parse(calls[0].body), { text: "hi" })
  })

  it("threads a post under the one it replies to", async () => {
    const { calls, fetchFn } = recorder(() => json(201, { data: { id: "2" } }))
    await client(CREDS, fetchFn).publish("more", [], "1")
    assert.deepEqual(JSON.parse(calls[0].body), { text: "more", reply: { in_reply_to_tweet_id: "1" } })
  })

  it("uploads a photo read from its URL", async () => {
    const { calls, fetchFn } = recorder((url) => (url.startsWith("https://img") ? new Response("jpg") : json(200, { data: { id: "m9" } })))
    assert.equal(await client(CREDS, fetchFn).uploadPhoto("https://img.example/a.jpg"), "m9")
    assert.equal(calls[1].url, "https://api.x.com/2/media/upload")
  })

  it("uploads a photo read from disk", async () => {
    const path = join(mkdtempSync(join(tmpdir(), "x-test-")), "a.jpg")
    writeFileSync(path, "jpg")
    const { calls, fetchFn } = recorder(() => json(200, { data: { id: "m7" } }))
    assert.equal(await client(CREDS, fetchFn).uploadPhoto(path), "m7")
    assert.equal(calls.length, 1)
    assert.equal(calls[0].body.get("media").name, "a.jpg")
  })

  it("treats a missing post as deleted", async () => {
    const { fetchFn } = recorder(() => json(404, { title: "Not Found" }))
    await client(CREDS, fetchFn).deletePost("1")
  })

  it("throws X's error text", async () => {
    const { fetchFn } = recorder(() => json(403, { title: "Forbidden", detail: "You are not allowed to create a Tweet with duplicate content." }))
    await assert.rejects(client(CREDS, fetchFn).createPost("hi", []), /^Error: X: You are not allowed to create a Tweet with duplicate content\.$/)
    await assert.rejects(client(CREDS, fetchFn).deletePost("1"), /X: You are not allowed/)
  })
})

describe("replace", () => {
  it("publishes the new post, then deletes the old one", async () => {
    const { calls, fetchFn } = recorder((url, init) => (init.method === "DELETE" ? json(200, {}) : json(201, { data: { id: "2" } })))
    assert.deepEqual(await client(CREDS, fetchFn).replace("1", "new", []), { id: "2", warning: null })
    assert.deepEqual(calls.map((c) => c.method), ["POST", "DELETE"])
    assert.equal(calls[1].url, "https://api.x.com/2/tweets/1")
  })

  it("deletes first when X refuses the new post as a duplicate", async () => {
    let posts = 0
    const { calls, fetchFn } = recorder((url, init) => {
      if (init.method === "DELETE") return json(200, {})
      return ++posts === 1 ? json(403, { detail: "duplicate content" }) : json(201, { data: { id: "3" } })
    })
    assert.deepEqual(await client(CREDS, fetchFn).replace("1", "same", []), { id: "3", warning: null })
    assert.deepEqual(calls.map((c) => c.method), ["POST", "DELETE", "POST"])
  })

  it("keeps the new post and warns when the old one cannot be deleted", async () => {
    const { fetchFn } = recorder((url, init) => (init.method === "DELETE" ? json(503, { title: "Service Unavailable" }) : json(201, { data: { id: "2" } })))
    const { id, warning } = await client(CREDS, fetchFn).replace("1", "new", [])
    assert.equal(id, "2")
    assert.match(warning, /old post 1 could not be deleted: X: Service Unavailable/)
  })

  it("leaves the old post when the new one fails for another reason", async () => {
    const { calls, fetchFn } = recorder(() => json(503, { title: "Service Unavailable" }))
    await assert.rejects(client(CREDS, fetchFn).replace("1", "new", []), /Service Unavailable/)
    assert.deepEqual(calls.map((c) => c.method), ["POST"])
  })
})
