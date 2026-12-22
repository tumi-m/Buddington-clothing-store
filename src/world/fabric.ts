// FILE: src/world/fabric.ts
// Cloth, made here rather than downloaded. Each weave is a height field over a
// 20 cm tile; its slope becomes the normal map and its height (in alpha) the
// small unevenness of the yarn's colour. Garment uv is in metres along the
// grain, so a stitch is the size a stitch is.

import * as THREE from 'three'

export type Weave = 'melton' | 'mohair' | 'shell' | 'waxed' | 'merino' | 'fleece' | 'twill'

export const TILE_M = 0.2
const N = 512

function lattice(period: number, seed: number) {
  const g = new Float32Array(period * period)
  let s = seed * 7919 + 17
  for (let i = 0; i < g.length; i++) {
    s = (Math.imul(s, 1664525) + 1013904223) | 0
    g[i] = ((s >>> 8) & 0xffff) / 65535
  }
  return (u: number, v: number) => {
    const x = u * period, y = v * period
    const i = Math.floor(x), j = Math.floor(y)
    const f = x - i, h = y - j
    const a = f * f * (3 - 2 * f), b = h * h * (3 - 2 * h)
    const at = (p: number, q: number) => g[(((q % period) + period) % period) * period + (((p % period) + period) % period)]
    return (at(i, j) * (1 - a) + at(i + 1, j) * a) * (1 - b) + (at(i, j + 1) * (1 - a) + at(i + 1, j + 1) * a) * b
  }
}

const TAU = Math.PI * 2

/** A knit stitch: two yarns leaning into a V, `cols` by `rows` to the tile. */
function stitch(u: number, v: number, cols: number, rows: number) {
  const x = ((u * cols) % 1) - 0.5
  const y = (v * rows + Math.abs(x) * 1.15) % 1
  const strand = Math.exp(-((Math.abs(x) - 0.23) ** 2) / 0.016)
  return strand * (0.55 + 0.45 * Math.sin(y * TAU))
}

function field(kind: Weave): { h: (u: number, v: number) => number; depth: number } {
  const a = lattice(8, 1), b = lattice(32, 2), c = lattice(96, 3), d = lattice(200, 4)
  switch (kind) {
    case 'melton':
      return { depth: 2.1, h: (u, v) => 0.18 * b(u, v) + 0.40 * c(u + 0.3 * b(u, v), v) + 0.42 * d(u, v) }
    case 'mohair':
      return {
        depth: 2.0,
        h: (u, v) => 0.30 * lattice2(u, v) + 0.30 * d(u * 1, v) + 0.24 * Math.sin((u * 100 + v * 0) * TAU) * 0.5 + 0.16 * Math.sin(v * 86 * TAU) * 0.5,
      }
    case 'shell':
      return {
        depth: 1.5,
        h: (u, v) => {
          const rip = Math.max(0, Math.cos(u * 40 * TAU) - 0.90) + Math.max(0, Math.cos(v * 40 * TAU) - 0.90)
          return 0.95 * Math.abs(a(u, v) - 0.5) + 0.42 * Math.abs(b(u, v) - 0.5) + rip * 2.2 + 0.05 * d(u, v)
        },
      }
    case 'waxed':
      return {
        depth: 1.9,
        h: (u, v) => 0.75 * Math.abs(a(u + 0.2 * b(u, v), v) - 0.5) + 0.40 * Math.abs(b(u, v) - 0.5) + 0.10 * Math.sin(u * 128 * TAU) * Math.sin(v * 128 * TAU) + 0.12 * d(u, v),
      }
    case 'merino':
      return { depth: 5.0, h: (u, v) => stitch(u, v, 30, 40) * 0.9 + 0.16 * d(u, v) + 0.08 * b(u, v) }
    case 'fleece':
      return { depth: 1.9, h: (u, v) => stitch(u, v, 92, 118) * 0.35 + 0.32 * c(u, v) + 0.30 * d(u, v) }
    case 'twill':
      return { depth: 1.8, h: (u, v) => 0.34 * Math.sin((u * 84 + v * 84) * TAU) * 0.5 + 0.22 * d(u, v) + 0.26 * b(u, v) }
  }
}

const slub = lattice(24, 9)
const slubLong = lattice(160, 10)
function lattice2(u: number, v: number) {
  return slub(u, v * 1) * 0.5 + slubLong(u * 1, v) * 0.5
}

const made = new Map<Weave, THREE.DataTexture>()

export function weave(kind: Weave): THREE.DataTexture {
  const hit = made.get(kind)
  if (hit) return hit
  const { h, depth } = field(kind)
  const z = new Float32Array(N * N)
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) z[j * N + i] = h(i / N, j / N)
  let mean = 0
  for (const v of z) mean += v
  mean /= z.length
  const px = new Uint8Array(N * N * 4)
  for (let j = 0; j < N; j++) {
    for (let i = 0; i < N; i++) {
      const at = (p: number, q: number) => z[((q + N) % N) * N + ((p + N) % N)]
      const dx = (at(i - 1, j) - at(i + 1, j)) * depth
      const dy = (at(i, j - 1) - at(i, j + 1)) * depth
      const l = 1 / Math.hypot(dx, dy, 1)
      const k = (j * N + i) * 4
      px[k] = (dx * l * 0.5 + 0.5) * 255
      px[k + 1] = (dy * l * 0.5 + 0.5) * 255
      px[k + 2] = (l * 0.5 + 0.5) * 255
      px[k + 3] = Math.min(255, Math.max(0, (0.5 + (z[j * N + i] - mean) * 0.9) * 255))
    }
  }
  const t = new THREE.DataTexture(px, N, N)
  t.wrapS = t.wrapT = THREE.RepeatWrapping
  t.magFilter = THREE.LinearFilter
  t.minFilter = THREE.LinearMipmapLinearFilter
  t.generateMipmaps = true
  t.anisotropy = 8
  t.repeat.set(1 / TILE_M, 1 / TILE_M)
  t.needsUpdate = true
  made.set(kind, t)
  return t
}
