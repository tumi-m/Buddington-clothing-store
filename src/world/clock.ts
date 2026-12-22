// FILE: src/world/clock.ts
// Frames simulated for each frame drawn. Always 1, except that a slow test
// renderer in development may raise it to see weather and cloth settle.

export const clock: { steps: number; /** Pins the flight to one moment. */ at?: number } = { steps: 1 }

if (import.meta.env.DEV) (window as unknown as { __field: typeof clock }).__field = clock
