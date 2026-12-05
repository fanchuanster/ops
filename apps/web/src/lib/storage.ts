import {
  DeleteObjectsCommand,
  GetObjectCommand,
  NoSuchKey,
  S3Client,
  S3ServiceException,
} from '@aws-sdk/client-s3'
import { Upload } from '@aws-sdk/lib-storage'
import { createReadStream, existsSync } from 'node:fs'
import path from 'node:path'
import { Readable } from 'node:stream'
import type { ReadableStream as NodeWebReadableStream } from 'node:stream/web'

import { objectStoreSettings } from './env'
import { logError } from './logError'

export interface StoredObject {
  size: number
  httpMetadata?: { contentType?: string }
  body: ReadableStream
  arrayBuffer(): Promise<ArrayBuffer>
}

export interface PutOptions {
  httpMetadata?: { contentType?: string }
}

export type ObjectBody = ReadableStream | ArrayBuffer | Uint8Array

export interface ObjectBucket {
  get(key: string, options?: { range?: { offset: number; length: number } }): Promise<StoredObject | null>
  put(key: string, body: ObjectBody, options?: PutOptions): Promise<{ size: number }>
  delete(keys: string | readonly string[]): Promise<void>
}

const DELETE_BATCH = 1000

let cached: { bucket: ObjectBucket; signature: string } | null = null

export async function objectBucket(): Promise<ObjectBucket | null> {
  return artifactBucket()
}

async function artifactBucket(): Promise<ObjectBucket | null> {
  const settings = objectStoreSettings()
  if (!settings) return null
  const signature = `${settings.endpoint}|${settings.bucket}|${settings.accessKeyId}`
  if (cached?.signature !== signature) {
    const client = new S3Client({
      region: 'auto',
      endpoint: settings.endpoint,
      forcePathStyle: true,
      credentials: {
        accessKeyId: settings.accessKeyId,
        secretAccessKey: settings.secretAccessKey,
      },
    })
    cached = { bucket: s3Bucket(client, settings.bucket), signature }
  }
  return cached.bucket
}

function isMissing(error: unknown): boolean {
  if (error instanceof NoSuchKey) return true
  if (!(error instanceof S3ServiceException)) return false
  return error.name === 'NoSuchKey' || error.$metadata?.httpStatusCode === 404
}

function isUnsatisfiableRange(error: unknown): boolean {
  return error instanceof S3ServiceException && error.$metadata?.httpStatusCode === 416
}

function nodeReadable(body: ReadableStream): Readable {
  return Readable.fromWeb(body as unknown as NodeWebReadableStream)
}

export function s3Bucket(client: S3Client, bucket: string): ObjectBucket {
  return {
    async get(key, options) {
      const range = options?.range
      try {
        const response = await client.send(
          new GetObjectCommand({
            Bucket: bucket,
            Key: key,
            Range: range ? `bytes=${range.offset}-${range.offset + range.length - 1}` : undefined,
          }),
        )
        const payload = response.Body
        if (!payload) return null
        return {
          size: response.ContentLength ?? 0,
          httpMetadata: { contentType: response.ContentType },
          get body() {
            return payload.transformToWebStream() as ReadableStream
          },
          async arrayBuffer() {
            const bytes = await payload.transformToByteArray()
            return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer
          },
        }
      } catch (error) {
        if (isMissing(error)) return null
        if (range && isUnsatisfiableRange(error)) {
          const empty = new Uint8Array(0)
          return {
            size: 0,
            body: new Blob([]).stream(),
            async arrayBuffer() {
              return empty.buffer
            },
          }
        }
        throw error
      }
    },

    async put(key, body, options) {
      const bytes = body instanceof ArrayBuffer ? new Uint8Array(body) : body
      const upload = new Upload({
        client,
        params: {
          Bucket: bucket,
          Key: key,
          Body: bytes instanceof Uint8Array ? bytes : nodeReadable(bytes),
          ContentType: options?.httpMetadata?.contentType,
        },
      })
      let size = bytes instanceof Uint8Array ? bytes.byteLength : 0
      upload.on('httpUploadProgress', (progress) => {
        if (typeof progress.loaded === 'number') size = Math.max(size, progress.loaded)
      })
      await upload.done()
      return { size }
    },

    async delete(keys) {
      const list = typeof keys === 'string' ? [keys] : [...keys]
      for (let start = 0; start < list.length; start += DELETE_BATCH) {
        const batch = list.slice(start, start + DELETE_BATCH)
        await client.send(
          new DeleteObjectsCommand({
            Bucket: bucket,
            Delete: { Objects: batch.map((Key) => ({ Key })), Quiet: true },
          }),
        )
      }
    },
  }
}

export async function copyObject(
  from: string,
  to: string,
  contentType?: string,
): Promise<number | null> {
  const bucket = await objectBucket()
  if (!bucket) return null

  const object = await bucket.get(from)
  if (!object) return null

  await bucket.put(to, object.body, {
    httpMetadata: { contentType: contentType ?? object.httpMetadata?.contentType },
  })
  return object.size
}

export async function deleteObjects(keys: readonly string[]): Promise<void> {
  const bucket = await artifactBucket()
  if (!bucket || keys.length === 0) return
  try {
    await bucket.delete([...keys])
  } catch (error) {
    logError('storage: delete objects', error)
  }
}

export async function isObjectStorageConfigured(): Promise<boolean> {
  return (await artifactBucket()) !== null
}

export async function artifactStream(storageKey: string): Promise<ReadableStream | null> {
  const bucket = await artifactBucket()
  if (!bucket) return null
  const object = await bucket.get(storageKey)
  return object?.body ?? null
}

export async function artifactBytes(storageKey: string): Promise<Uint8Array | null> {
  const bucket = await artifactBucket()
  if (bucket) {
    const object = await bucket.get(storageKey)
    if (!object) return null
    return new Uint8Array(await object.arrayBuffer())
  }

  const filePath = localArtifactPath(storageKey)
  if (!filePath) return null
  const { readFile } = await import('node:fs/promises')
  return new Uint8Array(await readFile(filePath))
}

export async function putObject(
  storageKey: string,
  bytes: Uint8Array,
  contentType: string,
): Promise<boolean> {
  const bucket = await artifactBucket()
  if (!bucket) return false
  await bucket.put(storageKey, bytes, { httpMetadata: { contentType } })
  return true
}

export async function objectRange(
  storageKey: string,
  offset: number,
  length: number,
): Promise<Uint8Array | null> {
  if (length <= 0) return new Uint8Array(0)

  const bucket = await artifactBucket()
  if (bucket) {
    const object = await bucket.get(storageKey, { range: { offset, length } })
    if (!object) return null
    return new Uint8Array(await object.arrayBuffer())
  }

  const filePath = localArtifactPath(storageKey)
  if (!filePath) return null
  const { open } = await import('node:fs/promises')
  const handle = await open(filePath, 'r')
  try {
    const buffer = new Uint8Array(length)
    const { bytesRead } = await handle.read(buffer, 0, length, offset)
    return buffer.subarray(0, bytesRead)
  } finally {
    await handle.close()
  }
}

export function localArtifactPath(storageKey: string): string | null {
  const root = path.resolve(process.env.LOCAL_ARTIFACT_ROOT || '/app/content')
  const candidate = path.resolve(root, storageKey)
  if (!candidate.startsWith(root + path.sep)) return null
  return existsSync(candidate) ? candidate : null
}

export function streamLocalArtifact(filePath: string): ReadableStream {
  const nodeStream = createReadStream(filePath)
  return new ReadableStream({
    start(controller) {
      nodeStream.on('data', (chunk) => controller.enqueue(new Uint8Array(chunk as Buffer)))
      nodeStream.on('end', () => controller.close())
      nodeStream.on('error', (error) => controller.error(error))
    },
    cancel() {
      nodeStream.destroy()
    },
  })
}
