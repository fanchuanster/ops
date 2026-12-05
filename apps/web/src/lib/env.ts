export type ServerEnv = Record<string, string | undefined>

export function serverEnv(): ServerEnv {
  return process.env
}

export function envValue(name: string): string | undefined {
  const value = process.env[name]?.trim()
  return value ? value : undefined
}

export interface ObjectStoreSettings {
  endpoint: string
  bucket: string
  accessKeyId: string
  secretAccessKey: string
}

export function objectStoreSettings(): ObjectStoreSettings | null {
  const endpoint = envValue('R2_ENDPOINT')
  const bucket = envValue('R2_BUCKET')
  const accessKeyId = envValue('R2_ACCESS_KEY_ID')
  const secretAccessKey = envValue('R2_SECRET_ACCESS_KEY')
  if (!endpoint || !bucket || !accessKeyId || !secretAccessKey) return null
  return { endpoint, bucket, accessKeyId, secretAccessKey }
}
