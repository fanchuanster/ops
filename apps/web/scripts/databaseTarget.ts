export function announceDatabaseTarget(): void {
  const url = process.env.DATABASE_URL?.trim()
  if (!url) {
    console.error('\n  DATABASE_URL is not set. Point it at the database this script should change.\n')
    process.exit(1)
  }
  const { hostname, port, pathname } = new URL(url)
  console.log(`\n  Target: ${hostname}${port ? `:${port}` : ''}${pathname}\n`)
}
