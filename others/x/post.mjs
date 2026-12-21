import { createHmac, randomBytes } from "node:crypto"

export const TEXT_LIMIT = 280
export const PHOTO_LIMIT = 4
export const KEY_NAMES = ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"]

const URL_PATTERN = /https?:\/\/\S+|\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:com|ca|org|net|io|co|ly|me|app|dev|tv|gg|uk|us|info|biz)\b(?::\d+)?(?:\/\S*)?/gi
const URL_WEIGHT = 23
const LIGHT_RANGES = [[0, 0x10ff], [0x2000, 0x200d], [0x2010, 0x201f], [0x2032, 0x2037]]
const EMOJI = /\p{Extended_Pictographic}|\p{Regional_Indicator}/u
const graphemes = new Intl.Segmenter("en", { granularity: "grapheme" })

const clusterWeight = (cluster) => {
  if (EMOJI.test(cluster)) return 2
  return [...cluster].reduce((n, char) => {
    const code = char.codePointAt(0)
    return n + (LIGHT_RANGES.some(([from, to]) => code >= from && code <= to) ? 1 : 2)
  }, 0)
}

export function xLength(text) {
  const urls = text.match(URL_PATTERN) ?? []
  const rest = text.replace(URL_PATTERN, "")
  return urls.length * URL_WEIGHT + [...graphemes.segment(rest)].reduce((n, { segment }) => n + clusterWeight(segment), 0)
}

export function xFit(text, room = TEXT_LIMIT) {
  if (xLength(text) <= room) return text
  let out = ""
  for (const { segment } of graphemes.segment(text)) {
    if (xLength(`${out}${segment}…`) > room) break
    out += segment
  }
  return `${out.trimEnd()}…`
}

export function postProblems(text, photos) {
  const problems = []
  if (!text.trim() && !photos.length) problems.push("X needs text or a photo")
  if (xLength(text) > TEXT_LIMIT) problems.push(`X allows ${TEXT_LIMIT} characters; this is ${xLength(text)}`)
  if (photos.length > PHOTO_LIMIT) problems.push(`X allows ${PHOTO_LIMIT} photos; this has ${photos.length}`)
  return problems
}

export function credentials(env) {
  const [key, secret, token, tokenSecret] = KEY_NAMES.map((name) => env[name] ?? "")
  return { key, secret, token, tokenSecret }
}

export const missingKeys = (env) => KEY_NAMES.filter((name) => !env[name])

const encode = (s) =>
  encodeURIComponent(s).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`)

export function oauthHeader(
  method,
  url,
  form,
  creds,
  nonce = randomBytes(16).toString("hex"),
  timestamp = Math.floor(Date.now() / 1000).toString()
) {
  const u = new URL(url)
  const oauth = {
    oauth_consumer_key: creds.key,
    oauth_nonce: nonce,
    oauth_signature_method: "HMAC-SHA1",
    oauth_timestamp: timestamp,
    oauth_token: creds.token,
    oauth_version: "1.0",
  }
  const params = [...u.searchParams.entries(), ...Object.entries(form), ...Object.entries(oauth)]
    .map(([k, v]) => [encode(k), encode(v)])
    .sort(([a, x], [b, y]) => (a === b ? (x < y ? -1 : 1) : a < b ? -1 : 1))
    .map(([k, v]) => `${k}=${v}`)
    .join("&")
  const base = [method.toUpperCase(), encode(`${u.origin}${u.pathname}`), encode(params)].join("&")
  const signature = createHmac("sha1", `${encode(creds.secret)}&${encode(creds.tokenSecret)}`).update(base).digest("base64")
  const fields = { ...oauth, oauth_signature: signature }
  return "OAuth " + Object.entries(fields).map(([k, v]) => `${encode(k)}="${encode(v)}"`).join(", ")
}

export function parseEnvFile(text) {
  return Object.fromEntries(
    text.split("\n")
      .map((line) => line.trim())
      .filter((line) => line && !line.startsWith("#") && line.includes("="))
      .map((line) => {
        const at = line.indexOf("=")
        return [line.slice(0, at).trim(), line.slice(at + 1).trim().replace(/^(["'])(.*)\1$/, "$2")]
      })
  )
}
