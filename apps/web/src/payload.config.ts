import path from 'path'
import { fileURLToPath } from 'url'

import { postgresAdapter } from '@payloadcms/db-postgres'
import { lexicalEditor } from '@payloadcms/richtext-lexical'
import { s3Storage } from '@payloadcms/storage-s3'
import { buildConfig, type Config } from 'payload'

import { BookCollections } from './collections/BookCollections'
import { CreditLedger } from './collections/CreditLedger'
import { CreditPurchases } from './collections/CreditPurchases'
import { Downloads } from './collections/Downloads'
import { Entitlements } from './collections/Entitlements'
import { Books } from './collections/Books'
import { Media } from './collections/Media'
import { ReadingProgress } from './collections/ReadingProgress'
import { Users } from './collections/Users'
import { apiDocs } from './plugins/apiDocs'
import { MEDIA_PREFIX } from './domain/bookStorage'
import { objectStoreSettings } from './lib/env'

const filename = fileURLToPath(import.meta.url)
const dirname = path.dirname(filename)

const serverURL = process.env.NEXT_PUBLIC_SERVER_URL || 'http://localhost:3000'
const objectStore = objectStoreSettings()

export function appConfig(db: Config['db']): Config {
  return {
    serverURL,
    cors: [serverURL],
    csrf: [serverURL],
    graphQL: {
      disable: true,
    },
    admin: {
      user: Users.slug,
    },
    collections: [
      Users,
      Media,
      Books,
      BookCollections,
      Downloads,
      Entitlements,
      CreditLedger,
      CreditPurchases,
      ReadingProgress,
    ],
    editor: lexicalEditor(),
    db,
    secret: process.env.PAYLOAD_SECRET || '',
    typescript: {
      outputFile: path.resolve(dirname, 'payload-types.ts'),
    },
    plugins: [
      s3Storage({
        enabled: objectStore !== null,
        collections: {
          [Media.slug]: { prefix: MEDIA_PREFIX },
        },
        bucket: objectStore?.bucket ?? '',
        config: {
          region: 'auto',
          endpoint: objectStore?.endpoint,
          forcePathStyle: true,
          credentials: {
            accessKeyId: objectStore?.accessKeyId ?? '',
            secretAccessKey: objectStore?.secretAccessKey ?? '',
          },
        },
      }),
      apiDocs(),
    ],
  }
}

export default buildConfig(
  appConfig(
    postgresAdapter({
      pool: {
        connectionString: process.env.DATABASE_URL || '',
      },
      push: false,
    }),
  ),
)
