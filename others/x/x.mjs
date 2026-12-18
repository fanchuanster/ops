import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { client, postUrl } from "./api.mjs"
import { TEXT_LIMIT, credentials, missingKeys, parseEnvFile, postProblems, xLength } from "./post.mjs"

const HERE = dirname(fileURLToPath(import.meta.url))
const KEYS_FILE = join(HERE, ".secrets", "x.env")
const USAGE = `usage:
  x check   (<text> | --text-file F) [--photo P]...
  x post    (<text> | --text-file F) [--photo P]... [--reply-to ID]
  x replace <id> (<text> | --text-file F) [--photo P]...
  x delete  <id>
P is a local path or an http(s) URL; up to 4.
--reply-to threads the post under the owner's own post ID.`

const fail = (code, message) => {
  console.error(message)
  process.exit(code)
}

function environment() {
  const fromFile = existsSync(KEYS_FILE) ? parseEnvFile(readFileSync(KEYS_FILE, "utf8")) : {}
  const env = { ...fromFile, ...Object.fromEntries(Object.entries(process.env).filter(([, v]) => v)) }
  const missing = missingKeys(env)
  if (missing.length) fail(3, `NO_KEYS: set ${missing.join(", ")} in ${KEYS_FILE} or the environment`)
  return env
}

function readPost(positionals, values) {
  const text = values["text-file"] ? readFileSync(values["text-file"], "utf8").trimEnd() : positionals.join(" ")
  const photos = values.photo ?? []
  const problems = postProblems(text, photos)
  return { text, photos, problems }
}

const report = (id, extra = {}) => console.log(JSON.stringify({ id, url: postUrl(id), ...extra }))

async function main() {
  const { positionals, values } = parseArgs({
    allowPositionals: true,
    options: { photo: { type: "string", multiple: true }, "text-file": { type: "string" }, "reply-to": { type: "string" }, help: { type: "boolean", short: "h" } },
  })
  const [command, ...rest] = positionals
  if (values.help || !command) fail(command ? 0 : 1, USAGE)

  if (command === "delete") {
    if (rest.length !== 1) fail(1, USAGE)
    await client(credentials(environment())).deletePost(rest[0])
    console.log(JSON.stringify({ deleted: rest[0] }))
    return
  }

  const replacing = command === "replace"
  if (replacing && !rest.length) fail(1, USAGE)
  const [oldId, words] = replacing ? [rest[0], rest.slice(1)] : [null, rest]
  const { text, photos, problems } = readPost(words, values)

  if (command === "check") {
    console.log(JSON.stringify({ length: xLength(text), limit: TEXT_LIMIT, photos: photos.length, problems }))
    if (problems.length) process.exit(2)
    return
  }
  if (!["post", "replace"].includes(command)) fail(1, USAGE)
  if (problems.length) fail(2, `INVALID: ${problems.join("; ")}`)

  const x = client(credentials(environment()))
  if (!replacing) return report(await x.publish(text, photos, values["reply-to"] ?? null))
  const { id, warning } = await x.replace(oldId, text, photos)
  report(id, { replaced: oldId, ...(warning ? { warning } : {}) })
}

main().catch((error) => fail(1, error instanceof Error ? error.message : String(error)))
