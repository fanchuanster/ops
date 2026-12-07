export class LengthMismatchError extends Error {
  constructor(expected: number, received: number) {
    super(`expected ${expected} bytes, received ${received}`)
    this.name = 'LengthMismatchError'
  }
}

export function exactLengthStream(expected: number): TransformStream<Uint8Array, Uint8Array> {
  let received = 0
  return new TransformStream<Uint8Array, Uint8Array>({
    transform(chunk, controller) {
      received += chunk.byteLength
      if (received > expected) {
        controller.error(new LengthMismatchError(expected, received))
        return
      }
      controller.enqueue(chunk)
    },
    flush(controller) {
      if (received !== expected) controller.error(new LengthMismatchError(expected, received))
    },
  })
}
