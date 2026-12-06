import { sqliteAdapter } from '@payloadcms/db-sqlite'
import { buildConfig, getPayload, type CollectionSlug, type Payload } from 'payload'
import { sql, type PostgresAdapter } from '@payloadcms/db-postgres'

import targetConfig, { appConfig } from '../src/payload.config'
import { announceDatabaseTarget } from './databaseTarget'

type Doc = Record<string, unknown> & { id: number | string }

const SKIPPED = new Set(['payload-preferences', 'payload-locked-documents', 'payload-migrations', 'payload-kv'])

interface CollectionPlan {
  slug: CollectionSlug
  references: Set<string>
  selfReferences: string[]
}

function sourceFile(): string {
  const file = process.env.D1_SQLITE_FILE?.trim()
  if (!file) {
    console.error('\n  D1_SQLITE_FILE is not set. Point it at the SQLite file loaded from `wrangler d1 export`.\n')
    process.exit(1)
  }
  return file
}

function plans(payload: Payload): CollectionPlan[] {
  return payload.config.collections
    .filter((collection) => !SKIPPED.has(collection.slug))
    .map((collection) => {
      const references = new Set<string>()
      const selfReferences: string[] = []
      for (const field of collection.flattenedFields) {
        if (field.type !== 'relationship' && field.type !== 'upload') continue
        const targets = Array.isArray(field.relationTo) ? field.relationTo : [field.relationTo]
        for (const target of targets) {
          if (target === collection.slug) selfReferences.push(field.name)
          else references.add(target)
        }
      }
      return { slug: collection.slug as CollectionSlug, references, selfReferences }
    })
}

function inDependencyOrder(all: CollectionPlan[]): CollectionPlan[] {
  const known = new Set(all.map((plan) => plan.slug as string))
  const placed = new Set<string>()
  const ordered: CollectionPlan[] = []
  while (ordered.length < all.length) {
    const ready = all.filter(
      (plan) =>
        !placed.has(plan.slug) &&
        [...plan.references].every((target) => placed.has(target) || !known.has(target)),
    )
    if (ready.length === 0) {
      const stuck = all.filter((plan) => !placed.has(plan.slug)).map((plan) => plan.slug)
      throw new Error(`circular references between collections: ${stuck.join(', ')}`)
    }
    for (const plan of ready) {
      placed.add(plan.slug)
      ordered.push(plan)
    }
  }
  return ordered
}

function referencedId(value: unknown): number | string | null {
  if (value === null || value === undefined) return null
  if (typeof value === 'object' && 'id' in (value as Doc)) return (value as Doc).id
  return value as number | string
}

function parentsFirst(docs: Doc[], selfReferences: string[]): Doc[] {
  if (selfReferences.length === 0) return docs
  const byId = new Map(docs.map((doc) => [String(doc.id), doc]))
  const placed = new Set<string>()
  const ordered: Doc[] = []
  const visit = (doc: Doc, trail: Set<string>) => {
    const key = String(doc.id)
    if (placed.has(key)) return
    if (trail.has(key)) throw new Error(`a ${key} refers back to itself through its own parents`)
    trail.add(key)
    for (const field of selfReferences) {
      const parent = byId.get(String(referencedId(doc[field])))
      if (parent) visit(parent, trail)
    }
    placed.add(key)
    ordered.push(doc)
  }
  for (const doc of docs) visit(doc, new Set())
  return ordered
}

async function readAll(payload: Payload, slug: CollectionSlug): Promise<Doc[]> {
  const result = await payload.db.find({ collection: slug, limit: 0, pagination: false, sort: 'id' })
  return result.docs as Doc[]
}

async function copyCollection(source: Payload, target: Payload, plan: CollectionPlan): Promise<number> {
  const docs = parentsFirst(await readAll(source, plan.slug), plan.selfReferences)
  for (const doc of docs) {
    await target.db.create({ collection: plan.slug, customID: doc.id, data: doc })
  }
  return docs.length
}

async function resetSequences(target: Payload): Promise<void> {
  await (target.db as unknown as PostgresAdapter).drizzle.execute(sql`
    DO $$
    DECLARE c record;
    BEGIN
      FOR c IN
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND column_default LIKE 'nextval(%'
      LOOP
        EXECUTE format(
          'SELECT setval(pg_get_serial_sequence(%L, %L), GREATEST((SELECT max(%I) FROM %I), 1), (SELECT max(%I) FROM %I) IS NOT NULL)',
          c.table_name, c.column_name, c.column_name, c.table_name, c.column_name, c.table_name);
      END LOOP;
    END $$;
  `)
}

const ISO_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T/

function normalized(value: unknown): unknown {
  if (value instanceof Date) return value.toISOString()
  if (typeof value === 'string' && ISO_TIMESTAMP.test(value)) return new Date(value).toISOString()
  if (Array.isArray(value)) return value.map(normalized)
  if (value && typeof value === 'object') {
    const entries = Object.keys(value)
      .sort()
      .map((key) => [key, normalized((value as Record<string, unknown>)[key])])
    return Object.fromEntries(entries)
  }
  return value ?? null
}

function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(normalized(a)) === JSON.stringify(normalized(b))
}

function differingFields(a: Doc, b: Doc): string[] {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)])
  return [...keys].filter((key) => !sameValue(a[key], b[key]))
}

async function verifyCollection(
  source: Payload,
  target: Payload,
  slug: CollectionSlug,
  problems: string[],
): Promise<void> {
  const [from, to] = await Promise.all([readAll(source, slug), readAll(target, slug)])
  const copiedById = new Map(to.map((doc) => [String(doc.id), doc]))
  let identical = 0
  for (const doc of from) {
    const copied = copiedById.get(String(doc.id))
    if (!copied) {
      problems.push(`${slug} ${doc.id} missing`)
      continue
    }
    const fields = differingFields(doc, copied)
    if (fields.length === 0) identical += 1
    else problems.push(`${slug} ${doc.id} differs in ${fields.join(', ')}`)
  }
  if (to.length !== from.length) problems.push(`${slug}: ${from.length} in D1, ${to.length} in Postgres`)
  console.log(`  verify  ${slug}: ${from.length} -> ${to.length}, ${identical} identical`)
}

async function verifyReaders(source: Payload, target: Payload, problems: string[]): Promise<void> {
  const [from, to] = await Promise.all([readAll(source, 'users'), readAll(target, 'users')])
  const copiedById = new Map(to.map((user) => [String(user.id), user]))
  let keepPassword = 0
  for (const user of from) {
    const copied = copiedById.get(String(user.id))
    if (!copied) continue
    if (!sameValue(user.credits, copied.credits)) {
      problems.push(`user ${user.id} credits ${user.credits} -> ${copied.credits}`)
    }
    if (sameValue(user.hash, copied.hash) && sameValue(user.salt, copied.salt)) keepPassword += 1
    else problems.push(`user ${user.id} password hash or salt differs`)
  }
  console.log(`  auth    ${keepPassword} of ${from.length} readers keep their password hash and salt`)

  const ledgerTotals = async (payload: Payload) => {
    const totals = new Map<string, number>()
    for (const entry of await readAll(payload, 'credit-ledger')) {
      const user = String(referencedId(entry.user))
      totals.set(user, (totals.get(user) ?? 0) + Number(entry.delta ?? 0))
    }
    return totals
  }
  const [sourceLedger, targetLedger] = await Promise.all([ledgerTotals(source), ledgerTotals(target)])
  for (const [user, total] of sourceLedger) {
    if (targetLedger.get(user) !== total) {
      problems.push(`ledger for user ${user}: ${total} -> ${targetLedger.get(user)}`)
    }
  }
  console.log(`  ledger  ${sourceLedger.size} readers' ledger totals compared`)
}

async function verify(source: Payload, target: Payload, ordered: CollectionPlan[]): Promise<string[]> {
  const problems: string[] = []
  for (const plan of ordered) await verifyCollection(source, target, plan.slug, problems)
  await verifyReaders(source, target, problems)
  return problems
}

async function main() {
  announceDatabaseTarget()
  const file = sourceFile()
  console.log(`  Source: ${file}\n`)

  const source = await getPayload({
    key: 'd1-source',
    config: buildConfig(appConfig(sqliteAdapter({ client: { url: `file:${file}` }, push: false }))),
  })
  const target = await getPayload({ config: targetConfig })

  const ordered = inDependencyOrder(plans(target))
  const verifyOnly = process.env.COPY_VERIFY_ONLY === '1'

  if (!verifyOnly) {
    const existing = await target.db.count({ collection: 'users' })
    if (existing.totalDocs > 0) {
      console.error('  The target already has readers. Copy only into a freshly migrated database.\n')
      process.exit(1)
    }
    for (const plan of ordered) {
      const copied = await copyCollection(source, target, plan)
      console.log(`  copied  ${plan.slug}: ${copied}`)
    }
    await resetSequences(target)
    console.log('  sequences reset past the highest copied ids\n')
  }

  const problems = await verify(source, target, ordered)
  if (problems.length > 0) {
    console.error(`\n  ${problems.length} problem(s); do not cut over:\n`)
    for (const problem of problems) console.error(`    - ${problem}`)
    process.exit(1)
  }
  console.log('\n  Copy verified.\n')
}

await main()
process.exit(0)
