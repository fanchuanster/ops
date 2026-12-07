import { MigrateUpArgs, MigrateDownArgs, sql } from '@payloadcms/db-postgres'

const cascading = [
  ['downloads', 'user_id', 'users'],
  ['downloads', 'book_id', 'books'],
  ['entitlements', 'user_id', 'users'],
  ['entitlements', 'book_id', 'books'],
  ['credit_ledger', 'user_id', 'users'],
  ['credit_purchases', 'user_id', 'users'],
  ['reading_progress', 'user_id', 'users'],
  ['reading_progress', 'book_id', 'books'],
] as const

async function setOnDelete(db: MigrateUpArgs['db'], action: 'cascade' | 'set null'): Promise<void> {
  for (const [table, column, target] of cascading) {
    const constraint = `${table}_${column}_${target}_id_fk`
    await db.execute(
      sql.raw(
        `ALTER TABLE "${table}" DROP CONSTRAINT "${constraint}", ADD CONSTRAINT "${constraint}" FOREIGN KEY ("${column}") REFERENCES "public"."${target}"("id") ON DELETE ${action} ON UPDATE no action;`,
      ),
    )
  }
}

export async function up({ db }: MigrateUpArgs): Promise<void> {
  await setOnDelete(db, 'cascade')
}

export async function down({ db }: MigrateDownArgs): Promise<void> {
  await setOnDelete(db, 'set null')
}
