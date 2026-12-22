// FILE: src/world/terrain.ts
// The lie of the land: level pasture that shelves into a vlei to the north.
// Ground, grass, plants and water all ask the same function, in both languages.

export const WATER = -0.35

export const TERRAIN_GLSL = /* glsl */ `
  const float WATER = ${WATER.toFixed(2)};
  float shoreZ(float x) {
    return -10.9 - 0.265 * x + 0.9 * sin(x * 0.16 + 0.6) + 0.80 * sin(x * 0.53) + 0.52 * sin(x * 1.21 + 2.0) + 0.22 * sin(x * 2.9 + 0.7);
  }
  float groundAt(vec2 p) {
    float far = smoothstep(1.4, 7.0, length(p));
    float swell = (0.075 * sin(p.x * 0.42 + 1.3) * sin(p.y * 0.36) + 0.030 * sin(p.x * 1.3 + p.y * 0.9)) * far;
    float in_ = shoreZ(p.x) - p.y;
    return swell - 1.25 * smoothstep(-2.4, 5.5, in_);
  }
`

const smooth = (a: number, b: number, v: number) => {
  const t = Math.min(1, Math.max(0, (v - a) / (b - a)))
  return t * t * (3 - 2 * t)
}

export function shoreZ(x: number): number {
  return -10.9 - 0.265 * x + 0.9 * Math.sin(x * 0.16 + 0.6) + 0.8 * Math.sin(x * 0.53) + 0.52 * Math.sin(x * 1.21 + 2) + 0.22 * Math.sin(x * 2.9 + 0.7)
}

export function groundAt(x: number, z: number): number {
  const far = smooth(1.4, 7, Math.hypot(x, z))
  const swell = (0.075 * Math.sin(x * 0.42 + 1.3) * Math.sin(z * 0.36) + 0.03 * Math.sin(x * 1.3 + z * 0.9)) * far
  return swell - 1.25 * smooth(-2.4, 5.5, shoreZ(x) - z)
}

/** Repeatable scatter: the same field grows on every visit. */
export function seeded(seed: number): () => number {
  let s = seed >>> 0
  return () => {
    s = (s + 0x6d2b79f5) >>> 0
    let t = s
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
