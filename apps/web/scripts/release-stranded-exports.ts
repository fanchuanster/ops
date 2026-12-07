import { announceDatabaseTarget } from './databaseTarget'


async function main() {
  announceDatabaseTarget()

  const { default: config } = await import('@payload-config')
  const { getPayload } = await import('payload')
  const payload = await getPayload({ config })

  const stranded = await payload.find({
    collection: 'books',
    where: {
      and: [
        { 'conversion.state': { equals: 'queued' } },
        { 'conversion.exportJob': { exists: true } },
      ],
    },
    limit: 500,
    depth: 0,
    overrideAccess: true,
  })

  const docs = stranded.docs.filter((book) => Boolean(book.conversion?.exportJob))

  if (docs.length === 0) {
    console.log('  Nothing stranded.\n')
    return
  }

  for (const book of docs) {
    await payload.update({
      collection: 'books',
      id: book.id,
      data: {
        conversion: {
          ...book.conversion,
          exportJob: null,
          exportAsset: null,
          exportStartedAt: null,
          message: null,
        },
      },
      overrideAccess: true,
    })
    console.log(`  released  ${book.id}  ${book.slug}`)
  }

  console.log(`\n  ${docs.length} book(s) released; the next tick will start them.\n`)
}

await main()
process.exit(0)
