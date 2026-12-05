import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const runOneJob = vi.fn()
const advanceMasterPipeline = vi.fn()

vi.mock('@payload-config', () => ({ default: {} }))
vi.mock('payload', () => ({ getPayload: async () => ({}) }))
vi.mock('../../../../../lib/conversion/runner', () => ({ runOneJob }))
vi.mock('../../../../../lib/masterPipeline', () => ({ advanceMasterPipeline }))

const { POST } = await import('./route')

const SECRET = 'a-tick-secret-of-enough-length'

function tick(authorization?: string): Request {
  return new Request('http://app:3000/api/conversion/tick', {
    method: 'POST',
    headers: authorization ? { authorization } : {},
  })
}

describe('who may advance the conversion clock', () => {
  const saved = process.env.CONVERTER_SECRET

  beforeEach(() => {
    process.env.CONVERTER_SECRET = SECRET
    runOneJob.mockReset().mockResolvedValue({ ran: false })
    advanceMasterPipeline.mockReset().mockResolvedValue(undefined)
  })

  afterEach(() => {
    if (saved === undefined) delete process.env.CONVERTER_SECRET
    else process.env.CONVERTER_SECRET = saved
  })

  it('refuses a tick without credentials and claims nothing', async () => {
    const response = await POST(tick())
    expect(response.status).toBe(401)
    expect(runOneJob).not.toHaveBeenCalled()
  })

  it('refuses a tick with the wrong secret and claims nothing', async () => {
    const response = await POST(tick('Bearer not-the-secret-at-all'))
    expect(response.status).toBe(401)
    expect(runOneJob).not.toHaveBeenCalled()
  })

  it('runs one job for a tick carrying the secret', async () => {
    const response = await POST(tick(`Bearer ${SECRET}`))
    expect(response.status).toBe(200)
    expect(runOneJob).toHaveBeenCalledTimes(1)
  })

  it('hides the endpoint when no secret is configured', async () => {
    delete process.env.CONVERTER_SECRET
    const response = await POST(tick(`Bearer ${SECRET}`))
    expect(response.status).toBe(404)
    expect(runOneJob).not.toHaveBeenCalled()
  })
})
