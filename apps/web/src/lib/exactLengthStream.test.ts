import { describe, expect, it } from 'vitest'

import { exactLengthStream, LengthMismatchError } from './exactLengthStream'

function source(...chunks: number[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const size of chunks) controller.enqueue(new Uint8Array(size))
      controller.close()
    },
  })
}

async function drain(stream: ReadableStream<Uint8Array>): Promise<number> {
  let total = 0
  const reader = stream.getReader()
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return total
    total += value.byteLength
  }
}

describe('a body held to its declared length', () => {
  it('passes a body of exactly the declared size', async () => {
    expect(await drain(source(4, 6).pipeThrough(exactLengthStream(10)))).toBe(10)
  })

  it('refuses a body longer than declared', async () => {
    await expect(drain(source(4, 7).pipeThrough(exactLengthStream(10)))).rejects.toBeInstanceOf(
      LengthMismatchError,
    )
  })

  it('refuses a body shorter than declared', async () => {
    await expect(drain(source(4).pipeThrough(exactLengthStream(10)))).rejects.toBeInstanceOf(
      LengthMismatchError,
    )
  })
})
