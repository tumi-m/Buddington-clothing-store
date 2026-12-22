// FILE: src/world/persist.ts
// People open this page on trains. One dropped request is not an answer, so
// everything the field downloads is asked for again before it is given up.

const PAUSES = [600, 2200]

export async function persist<T>(task: () => Promise<T>): Promise<T> {
  for (const pause of PAUSES) {
    try { return await task() } catch { await new Promise(done => setTimeout(done, pause)) }
  }
  return task()
}
