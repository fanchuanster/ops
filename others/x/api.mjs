import { openAsBlob } from "node:fs"
import { basename } from "node:path"
import { oauthHeader } from "./post.mjs"

const API = "https://api.x.com/2"
const TIMEOUT_MS = 20000

export const postUrl = (id) => `https://x.com/i/status/${id}`

async function errorText(res) {
  const body = await res.json().catch(() => null)
  return body?.errors?.map((e) => e.message).filter(Boolean).join("; ") || body?.detail || body?.title || `HTTP ${res.status}`
}

export function client(creds, fetchFn = fetch) {
  const call = (method, url, init = {}) =>
    fetchFn(url, {
      ...init,
      method,
      headers: { ...init.headers, Authorization: oauthHeader(method, url, {}, creds) },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })

  async function readPhoto(photo) {
    if (!/^https?:\/\//i.test(photo)) return { blob: await openAsBlob(photo), name: basename(photo) }
    const res = await fetchFn(photo, { signal: AbortSignal.timeout(TIMEOUT_MS) })
    if (!res.ok) throw new Error(`X: photo ${photo} could not be read (HTTP ${res.status})`)
    return { blob: await res.blob(), name: basename(new URL(photo).pathname) || "photo" }
  }

  async function uploadPhoto(photo) {
    const { blob, name } = await readPhoto(photo)
    const form = new FormData()
    form.append("media", blob, name)
    form.append("media_category", "tweet_image")
    const res = await call("POST", `${API}/media/upload`, { body: form })
    if (!res.ok) throw new Error(`X: ${await errorText(res)}`)
    const { data } = await res.json()
    return data.id
  }

  async function createPost(text, mediaIds, replyTo = null) {
    const body = {
      text,
      ...(mediaIds.length ? { media: { media_ids: mediaIds } } : {}),
      ...(replyTo ? { reply: { in_reply_to_tweet_id: replyTo } } : {}),
    }
    const res = await call("POST", `${API}/tweets`, { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } })
    if (!res.ok) throw new Error(`X: ${await errorText(res)}`)
    const { data } = await res.json()
    return data.id
  }

  async function deletePost(id) {
    const res = await call("DELETE", `${API}/tweets/${id}`)
    if (res.ok || res.status === 404) return
    throw new Error(`X: ${await errorText(res)}`)
  }

  async function publish(text, photos, replyTo = null) {
    const media = await Promise.all(photos.map(uploadPhoto))
    return createPost(text, media, replyTo)
  }

  async function replace(oldId, text, photos) {
    const media = await Promise.all(photos.map(uploadPhoto))
    try {
      const id = await createPost(text, media)
      const warning = await deletePost(oldId).then(() => null, (error) => `new post ${id} is up but old post ${oldId} could not be deleted: ${error.message}`)
      return { id, warning }
    } catch (error) {
      if (!/duplicate/i.test(String(error))) throw error
      await deletePost(oldId)
      return { id: await createPost(text, media), warning: null }
    }
  }

  return { uploadPhoto, createPost, deletePost, publish, replace }
}
