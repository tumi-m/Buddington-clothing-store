// FILE: src/world/clothSim.ts
// Cloth on an invisible wearer. Only a coarse cage is simulated here (about a
// thousand points, small-step XPBD); the detailed garment follows it on the
// GPU, four weights a vertex, so pressed details survive any wind.

import type { GarmentAsset } from './garmentAsset'

/** ax ay az bx by bz ra rb, metres. Printed from scripts/blender/body.py. */
const WEARER: readonly (readonly number[])[] = [
  [-0.07, 0.93, -0.012, 0.07, 0.93, -0.012, 0.106, 0.106],
  [-0.05, 1.06, 0.005, 0.05, 1.06, 0.005, 0.1, 0.1],
  [-0.052, 1.19, 0.005, 0.052, 1.19, 0.005, 0.103, 0.103],
  [-0.066, 1.32, -0.002, 0.066, 1.32, -0.002, 0.11, 0.11],
  [-0.095, 1.44, -0.014, 0.095, 1.44, -0.014, 0.078, 0.078],
  [0, 1.49, -0.018, 0, 1.6, 0, 0.057, 0.057],
  [0.092, 0.935, 0, 0.108, 0.51, 0.012, 0.073, 0.073],
  [0.108, 0.51, 0.012, 0.12, 0.095, -0.025, 0.049, 0.049],
  [-0.092, 0.935, 0, -0.108, 0.51, 0.012, 0.073, 0.073],
  [-0.108, 0.51, 0.012, -0.12, 0.095, -0.025, 0.049, 0.049],
  [0.17, 1.432, -0.012, 0.205, 1.345, -0.024, 0.055, 0.051],
  [0.205, 1.345, -0.024, 0.234, 1.258, -0.029, 0.051, 0.047],
  [0.234, 1.258, -0.029, 0.258, 1.172, -0.026, 0.047, 0.043],
  [0.258, 1.172, -0.026, 0.276, 1.086, -0.015, 0.043, 0.041],
  [0.276, 1.086, -0.015, 0.289, 1, 0.004, 0.041, 0.035],
  [0.289, 1, 0.004, 0.296, 0.915, 0.03, 0.035, 0.029],
  [-0.17, 1.432, -0.012, -0.205, 1.345, -0.024, 0.055, 0.051],
  [-0.205, 1.345, -0.024, -0.234, 1.258, -0.029, 0.051, 0.047],
  [-0.234, 1.258, -0.029, -0.258, 1.172, -0.026, 0.047, 0.043],
  [-0.258, 1.172, -0.026, -0.276, 1.086, -0.015, 0.043, 0.041],
  [-0.276, 1.086, -0.015, -0.289, 1, 0.004, 0.041, 0.035],
  [-0.289, 1, 0.004, -0.296, 0.915, 0.03, 0.035, 0.029],
]

export interface ClothSpec {
  /** kg per square metre: what decides how late the hem arrives. */
  weight: number
  /** 0 limp .. 1 stiff */
  body: number
  /** 0 .. 1: how firmly a cord or a rib gathers the hem and cuffs to the wearer. */
  cord?: number
}

const SUBSTEPS = 5
const GRAVITY = 9.81
const NEAR = 3 // capsules considered per point
// Cloth on a wearer is not a sail: it leaks, it is held at the neck, and the body
// parts the stream before it arrives. It feels this much of the air going by.
const FELT = 0.435
// Below the hip, where cloth hangs clear of the wearer:
const SPILL = 1 // how much harder it is thrown about at gale
const STREAM = 0.9 // how strongly the lee side is drawn out downwind
const HEM_SLACK = 0.14 // metres further it may travel before the rest holds it back
const HEM_EASE = 0.3 // how much less it wants to hang straight
const BATTEN = 0.4 // how much a run of cloth resists curling up, times its body squared
const CORD = 0.03 // share of the way back to the wearer that a full cord pulls, each substep
const TUCK = 0.018 // metres that covered cloth is drawn in

export class ClothSim {
  readonly n: number
  readonly x: Float32Array
  /** Two texels a point: rotation from rest, then translation. */
  readonly bones: Float32Array
  private readonly rest: Float32Array
  private readonly p: Float32Array
  private readonly v: Float32Array
  private readonly f: Float32Array
  private readonly tris: Uint16Array
  private readonly hold: Float32Array
  /** 1 in the body of the garment, less down a sleeve, which has an arm in it. */
  private readonly loose: Float32Array
  /** The same, by point: 1 on a sleeve, and on a trouser leg. */
  private readonly arm: Float32Array
  private readonly links: Uint16Array
  private readonly linkLen: Float32Array
  private readonly linkSoft: Float32Array
  private readonly stretchCount: number
  private readonly battens: Uint16Array
  private readonly battenLen: Float32Array
  private readonly battenSoft: number
  private readonly pairs: Uint16Array
  private readonly pairLen: Float32Array
  private readonly capIndex: Uint8Array
  private readonly capRadius: Float32Array
  /** Cloth lying on cloth: point, then the three corners it lies over or under. */
  private readonly layers: Uint16Array
  /** Its place in that triangle, and how far off it, signed: the side it keeps. */
  private readonly layerAt: Float32Array
  /** 1 where the point is the one underneath. */
  private readonly under: Uint8Array
  /** On a sleeve: the length of arm inside it, and which side of it this is. */
  private readonly armCap: Int8Array
  private readonly armSide: Float32Array
  private readonly ring: Uint16Array
  private readonly ringStart: Uint32Array
  private readonly ringC: Float32Array
  private readonly frame0: Float32Array
  /** How firmly each point is gathered in. */
  private readonly cord: Float32Array
  private readonly invMass: number
  /** Heavy cloth flaps slowly. */
  private readonly beat: number
  private spare = 0
  private phase = 0

  constructor(asset: GarmentAsset, spec: ClothSpec) {
    const n = asset.cage.length / 3
    this.n = n
    this.rest = asset.cage
    this.x = asset.cage.slice()
    this.p = asset.cage.slice()
    this.v = new Float32Array(n * 3)
    this.f = new Float32Array(n * 3)
    this.tris = asset.cageTris
    this.hold = asset.hold
    this.pairs = asset.pairs
    this.arm = new Float32Array(n)
    let top = 0
    for (let i = 0; i < n; i++) top = Math.max(top, this.rest[i * 3 + 1])
    // What ends at the waist is trousers, and has a leg in each leg.
    const legs = top < 1.2
    for (let i = 0; i < n; i++) {
      const x = Math.abs(this.rest[i * 3]), y = this.rest[i * 3 + 1]
      this.arm[i] = Math.min(1, Math.max(0, legs ? (0.84 - y) / 0.1 : y > 0.86 ? (x - 0.19) / 0.05 : 0))
    }
    this.cord = new Float32Array(n)
    if (spec.cord) {
      const part = this.findParts()
      const ends = [Infinity, Infinity, Infinity]
      for (let i = 0; i < n; i++) ends[part[i]] = Math.min(ends[part[i]], this.rest[i * 3 + 1])
      for (let i = 0; i < n; i++) {
        const up = this.rest[i * 3 + 1] - ends[part[i]]
        this.cord[i] = CORD * spec.cord * Math.min(1, Math.max(0, (0.12 - up) / 0.05))
      }
    }
    this.loose = new Float32Array(this.tris.length / 3)
    for (let t = 0; t < this.tris.length; t += 3) {
      const [i, j, k] = [this.tris[t] * 3, this.tris[t + 1] * 3, this.tris[t + 2] * 3]
      const x = Math.abs(this.rest[i] + this.rest[j] + this.rest[k]) / 3
      const y = (this.rest[i + 1] + this.rest[j + 1] + this.rest[k + 1]) / 3
      this.loose[t / 3] = legs ? 0.6 : y > 0.86 && x > 0.2 ? 0.5 : 1
    }
    this.bones = new Float32Array(n * 8)

    // Stretch edges, then a bend link across every edge two triangles share.
    const opposite = new Map<number, number[]>()
    let area = 0
    for (let t = 0; t < this.tris.length; t += 3) {
      const [a, b, c] = [this.tris[t], this.tris[t + 1], this.tris[t + 2]]
      area += this.triArea(a, b, c)
      for (const [i, j, k] of [[a, b, c], [b, c, a], [c, a, b]]) {
        const key = Math.min(i, j) * 65536 + Math.max(i, j)
        const o = opposite.get(key)
        if (o) o.push(k)
        else opposite.set(key, [k])
      }
    }
    this.invMass = n / (area * spec.weight)
    this.beat = 0.62 / Math.sqrt(spec.weight)
    const keys = [...opposite.keys()]
    const bends = [...opposite.values()].filter(o => o.length === 2 && o[0] !== o[1])
    this.stretchCount = keys.length
    const total = keys.length + bends.length
    this.links = new Uint16Array(total * 2)
    this.linkLen = new Float32Array(total)
    this.linkSoft = new Float32Array(total)
    keys.forEach((key, i) => {
      this.links[i * 2] = Math.floor(key / 65536)
      this.links[i * 2 + 1] = key % 65536
      this.linkSoft[i] = 1
    })
    bends.forEach((o, k) => {
      const i = keys.length + k
      this.links[i * 2] = o[0]
      this.links[i * 2 + 1] = o[1]
      this.linkSoft[i] = 0.015 + 0.16 * spec.body * spec.body
    })
    for (let i = 0; i < total; i++) this.linkLen[i] = this.gap(this.links[i * 2], this.links[i * 2 + 1])
    this.battens = this.findBattens(keys)
    this.battenLen = Float32Array.from({ length: this.battens.length / 2 }, (_, i) => this.gap(this.battens[i * 2], this.battens[i * 2 + 1]))
    this.battenSoft = BATTEN * spec.body * spec.body
    this.pairLen = new Float32Array(this.pairs.length / 2)
    for (let i = 0; i < this.pairLen.length; i++) this.pairLen[i] = this.gap(this.pairs[i * 2], this.pairs[i * 2 + 1])

    // Each point only ever meets the few capsules nearest to it, and never at a
    // radius that would push it out of the shape it was draped in.
    this.capIndex = new Uint8Array(n * NEAR)
    this.capRadius = new Float32Array(n * NEAR)
    for (let i = 0; i < n; i++) {
      const d = WEARER.map((_, c) => ({ c, d: this.capDistance(i, c) })).sort((a, b) => a.d - b.d)
      for (let k = 0; k < NEAR; k++) {
        this.capIndex[i * NEAR + k] = d[k].c
        this.capRadius[i * NEAR + k] = Math.min(0.006, d[k].d)
      }
    }

    // A gale moves a sleeve further in a step than an arm is thick, so a sleeve
    // point also remembers which side of the arm it started on. So does a trouser
    // leg, or a gust passes the front of it through the shin and leaves it there.
    this.armCap = new Int8Array(n).fill(-1)
    this.armSide = new Float32Array(n * 3)
    for (let i = 0; i < n; i++) {
      if (this.arm[i] < 0.5) continue
      let best = 0.12
      WEARER.forEach((c, k) => {
        const limb = legs ? c[1] < 0.95 && Math.abs(c[0]) > 0.08 : c[1] > 0.95 && Math.abs(c[0]) > 0.165
        if (!limb || c[0] * this.rest[i * 3] < 0) return
        const d = this.capDistance(i, k)
        if (d < best) { best = d; this.armCap[i] = k }
      })
      if (this.armCap[i] < 0) continue
      const q = this.fromAxis(WEARER[this.armCap[i]], this.rest, i * 3)
      const l = Math.hypot(q[0], q[1], q[2]) + 1e-9
      this.armSide.set([q[0] / l, q[1] / l, q[2] / l], i * 3)
    }

    // Frames: two fixed combinations of neighbours that give the rest tangents.
    const near: Set<number>[] = Array.from({ length: n }, () => new Set<number>())
    for (let i = 0; i < this.stretchCount; i++) {
      near[this.links[i * 2]].add(this.links[i * 2 + 1])
      near[this.links[i * 2 + 1]].add(this.links[i * 2])
    }
    const lying = this.findLayers(near)
    this.layers = Uint16Array.from(lying.flatMap(l => l.corners))
    this.layerAt = Float32Array.from(lying.flatMap(l => l.at))
    const normal = this.restNormals()
    this.under = Uint8Array.from(lying, ({ corners: [i, a, b, c], at }) => {
      const t = this.against(this.rest, i * 3, a * 3, b * 3, c * 3)
      return (normal[i * 3] * t[3] + normal[i * 3 + 1] * t[4] + normal[i * 3 + 2] * t[5]) * at[2] < 0 ? 1 : 0
    })
    this.ringStart = new Uint32Array(n + 1)
    for (let i = 0; i < n; i++) this.ringStart[i + 1] = this.ringStart[i] + near[i].size
    this.ring = new Uint16Array(this.ringStart[n])
    this.ringC = new Float32Array(this.ringStart[n] * 2)
    this.frame0 = new Float32Array(n * 9)
    for (let i = 0; i < n; i++) this.buildFrame(i, [...near[i]], normal)
    this.writeBones()
  }

  /** 0 the body, 1 and 2 the sleeves, all the way to the cuffs. Those hang lower than
   *  a short hem does, so height cannot tell them apart: the cloth is followed down. */
  private findParts(): Uint8Array {
    const unknown = 3
    const part = new Uint8Array(this.n).fill(unknown)
    for (let i = 0; i < this.n; i++) {
      if (this.rest[i * 3 + 1] > 0.86) part[i] = this.arm[i] < 0.5 ? 0 : this.rest[i * 3] < 0 ? 1 : 2
    }
    for (let grew = true; grew;) {
      grew = false
      for (let t = 0; t < this.tris.length; t += 3) {
        const [a, b, c] = [this.tris[t], this.tris[t + 1], this.tris[t + 2]]
        const known = Math.min(part[a], part[b], part[c])
        if (known === unknown) continue
        for (const i of [a, b, c]) if (part[i] === unknown) { part[i] = known; grew = true }
      }
    }
    // A piece with nothing above to follow, such as a loose tab, goes with the body.
    for (let i = 0; i < this.n; i++) if (part[i] === unknown) part[i] = 0
    return part
  }

  /** Straight runs of three edges. A bend link only sees one crease at a time, and
   *  a heavy cloth resists the whole curve: without these it folds like paper. */
  private findBattens(keys: number[]): Uint16Array {
    const near: number[][] = Array.from({ length: this.n }, () => [])
    for (const key of keys) {
      const a = Math.floor(key / 65536), b = key % 65536
      near[a].push(b); near[b].push(a)
    }
    const r = this.rest
    const onward = (from: number, at: number) => {
      const [fx, fy, fz] = [0, 1, 2].map(k => r[at * 3 + k] - r[from * 3 + k])
      let best = 0.88 * Math.hypot(fx, fy, fz)
      let next = -1
      for (const j of near[at]) {
        const [x, y, z] = [0, 1, 2].map(k => r[j * 3 + k] - r[at * 3 + k])
        const along = (x * fx + y * fy + z * fz) / Math.hypot(x, y, z)
        if (along > best) { best = along; next = j }
      }
      return next
    }
    const runs = new Set<number>()
    near.forEach((js, i) => js.forEach(j => {
      const k = onward(i, j)
      const l = k < 0 ? -1 : onward(j, k)
      if (l >= 0 && l !== i) runs.add(Math.min(i, l) * 65536 + Math.max(i, l))
    }))
    return Uint16Array.from([...runs].flatMap(key => [Math.floor(key / 65536), key % 65536]))
  }

  private triArea(a: number, b: number, c: number): number {
    const r = this.rest
    const ux = r[b * 3] - r[a * 3], uy = r[b * 3 + 1] - r[a * 3 + 1], uz = r[b * 3 + 2] - r[a * 3 + 2]
    const vx = r[c * 3] - r[a * 3], vy = r[c * 3 + 1] - r[a * 3 + 1], vz = r[c * 3 + 2] - r[a * 3 + 2]
    return Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) / 2
  }

  private gap(i: number, j: number): number {
    const r = this.rest
    return Math.hypot(r[i * 3] - r[j * 3], r[i * 3 + 1] - r[j * 3 + 1], r[i * 3 + 2] - r[j * 3 + 2])
  }

  private capDistance(i: number, c: number): number {
    const k = WEARER[c]
    const r = this.rest
    const ax = k[3] - k[0], ay = k[4] - k[1], az = k[5] - k[2]
    const qx = r[i * 3] - k[0], qy = r[i * 3 + 1] - k[1], qz = r[i * 3 + 2] - k[2]
    const t = Math.min(1, Math.max(0, (qx * ax + qy * ay + qz * az) / (ax * ax + ay * ay + az * az)))
    return Math.hypot(qx - ax * t, qy - ay * t, qz - az * t) - (k[6] * (1 - t) + k[7] * t)
  }

  /** Where one front lies over the other, or a lapel over the chest. Found once,
   *  in the shape the tailor left, where every layer is still on its own side. */
  private findLayers(near: Set<number>[]): { corners: number[]; at: number[] }[] {
    const { rest: r, tris, n } = this
    const found: { corners: number[]; at: number[] }[] = []
    for (let i = 0; i < n; i++) {
      // Not the cloth it is part of. No further than that: a button joins two
      // fronts, and it is beside the button that they must be told apart.
      const own = new Set([i, ...near[i]])
      let best = 0.03
      let hit: { corners: number[]; at: number[] } | null = null
      for (let t = 0; t < tris.length; t += 3) {
        if (own.has(tris[t]) || own.has(tris[t + 1]) || own.has(tris[t + 2])) continue
        const at = this.against(r, i * 3, tris[t] * 3, tris[t + 1] * 3, tris[t + 2] * 3)
        if (at[0] < -0.02 || at[1] < -0.02 || at[0] + at[1] > 1.02 || Math.abs(at[2]) >= best || Math.abs(at[2]) < 0.0015) continue
        best = Math.abs(at[2])
        hit = { corners: [i, tris[t], tris[t + 1], tris[t + 2]], at: [at[0], at[1], at[2]] }
      }
      if (hit) found.push(hit)
    }
    return found
  }

  private readonly off6 = new Float32Array(6)

  /** A point against a triangle: two weights, signed height, unit normal. */
  private against(q: Float32Array, i: number, a: number, b: number, c: number): Float32Array {
    const ux = q[b] - q[a], uy = q[b + 1] - q[a + 1], uz = q[b + 2] - q[a + 2]
    const wx = q[c] - q[a], wy = q[c + 1] - q[a + 1], wz = q[c + 2] - q[a + 2]
    let nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx
    const l2 = nx * nx + ny * ny + nz * nz + 1e-18
    const dx = q[i] - q[a], dy = q[i + 1] - q[a + 1], dz = q[i + 2] - q[a + 2]
    const o = this.off6
    o[0] = ((dy * wz - dz * wy) * nx + (dz * wx - dx * wz) * ny + (dx * wy - dy * wx) * nz) / l2
    o[1] = ((uy * dz - uz * dy) * nx + (uz * dx - ux * dz) * ny + (ux * dy - uy * dx) * nz) / l2
    const l = Math.sqrt(l2)
    nx /= l; ny /= l; nz /= l
    o[2] = dx * nx + dy * ny + dz * nz
    o[3] = nx; o[4] = ny; o[5] = nz
    return o
  }

  /** Each layer stays on its own side of the one it lies against, for as long as
   *  it lies against it: a front that has blown open is free. */
  private keepLayers() {
    const { p, layers, layerAt } = this
    for (let k = 0, m = 0; k < layers.length; k += 4, m += 3) {
      const i = layers[k] * 3, a = layers[k + 1] * 3, b = layers[k + 2] * 3, c = layers[k + 3] * 3
      const at = this.against(p, i, a, b, c)
      if (at[0] < -1 || at[1] < -1 || at[0] + at[1] > 2) continue
      const side = layerAt[m + 2] < 0 ? -1 : 1
      const gap = Math.min(0.012, 0.9 * Math.abs(layerAt[m + 2])) - side * at[2]
      if (gap <= 0 || gap > 0.09) continue
      const u = Math.min(1, Math.max(0, at[0])), v = Math.min(1 - u, Math.max(0, at[1])), w = 1 - u - v
      const s = (side * gap) / (1 + u * u + v * v + w * w)
      const nx = at[3] * s, ny = at[4] * s, nz = at[5] * s
      p[i] += nx; p[i + 1] += ny; p[i + 2] += nz
      p[a] -= nx * w; p[a + 1] -= ny * w; p[a + 2] -= nz * w
      p[b] -= nx * u; p[b + 1] -= ny * u; p[b + 2] -= nz * u
      p[c] -= nx * v; p[c + 1] -= ny * v; p[c + 2] -= nz * v
    }
  }

  /** What the detailed cloth needs to know of all this. Covered cloth is tucked in
   *  a little, since the detail is finer than the cage that holds it apart. Cloth
   *  no longer covered says so, and loses the shadow that was baked into it. */
  private writeLayers() {
    const { x, layers, bones, under } = this
    for (let k = 0, m = 0; k < layers.length; k += 4, m++) {
      const at = this.against(x, layers[k] * 3, layers[k + 1] * 3, layers[k + 2] * 3, layers[k + 3] * 3)
      const past = Math.max(0, -at[0], -at[1], at[0] + at[1] - 1)
      const open = Math.min(1, Math.max(past * 1.6, (Math.abs(at[2]) - 0.022) * 22, 0))
      const b = layers[k] * 8
      bones[b + 7] = open
      if (!under[m]) continue
      const f = this.readFrame(layers[k], x)
      const tuck = TUCK * (1 - open)
      bones[b + 4] -= f[6] * tuck; bones[b + 5] -= f[7] * tuck; bones[b + 6] -= f[8] * tuck
    }
  }

  private restNormals(): Float32Array {
    const out = new Float32Array(this.n * 3)
    const r = this.rest
    for (let t = 0; t < this.tris.length; t += 3) {
      const a = this.tris[t] * 3, b = this.tris[t + 1] * 3, c = this.tris[t + 2] * 3
      const ux = r[b] - r[a], uy = r[b + 1] - r[a + 1], uz = r[b + 2] - r[a + 2]
      const vx = r[c] - r[a], vy = r[c + 1] - r[a + 1], vz = r[c + 2] - r[a + 2]
      const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx
      for (const i of [a, b, c]) { out[i] += nx; out[i + 1] += ny; out[i + 2] += nz }
    }
    for (let i = 0; i < this.n; i++) {
      const l = Math.hypot(out[i * 3], out[i * 3 + 1], out[i * 3 + 2]) || 1
      out[i * 3] /= l; out[i * 3 + 1] /= l; out[i * 3 + 2] /= l
    }
    return out
  }

  private buildFrame(i: number, near: number[], normal: Float32Array) {
    const r = this.rest
    const nx = normal[i * 3], ny = normal[i * 3 + 1], nz = normal[i * 3 + 2]
    const sx = Math.abs(ny) < 0.9 ? 0 : 1, sy = sx ? 0 : 1
    let tx = sy * nz, ty = -sx * nz, tz = sx * ny - sy * nx
    const tl = Math.hypot(tx, ty, tz) || 1
    tx /= tl; ty /= tl; tz /= tl
    const bx = ny * tz - nz * ty, by = nz * tx - nx * tz, bz = nx * ty - ny * tx
    let saa = 1e-9, sab = 0, sbb = 1e-9
    const co = near.map(j => {
      const dx = r[j * 3] - r[i * 3], dy = r[j * 3 + 1] - r[i * 3 + 1], dz = r[j * 3 + 2] - r[i * 3 + 2]
      const a = dx * tx + dy * ty + dz * tz
      const b = dx * bx + dy * by + dz * bz
      saa += a * a; sab += a * b; sbb += b * b
      return [a, b] as const
    })
    const det = saa * sbb - sab * sab || 1e-12
    near.forEach((j, k) => {
      const at = this.ringStart[i] + k
      const [a, b] = co[k]
      this.ring[at] = j
      this.ringC[at * 2] = (sbb * a - sab * b) / det
      this.ringC[at * 2 + 1] = (saa * b - sab * a) / det
    })
    this.frame0.set(this.readFrame(i, r), i * 9)
  }

  private readonly out9 = new Float32Array(9)

  /** Orthonormal tangent, bitangent, normal at a point. */
  private readFrame(i: number, x: Float32Array): Float32Array {
    let ax = 0, ay = 0, az = 0, bx = 0, by = 0, bz = 0
    const px = x[i * 3], py = x[i * 3 + 1], pz = x[i * 3 + 2]
    for (let k = this.ringStart[i]; k < this.ringStart[i + 1]; k++) {
      const j = this.ring[k] * 3
      const c = this.ringC[k * 2], d = this.ringC[k * 2 + 1]
      const dx = x[j] - px, dy = x[j + 1] - py, dz = x[j + 2] - pz
      ax += dx * c; ay += dy * c; az += dz * c
      bx += dx * d; by += dy * d; bz += dz * d
    }
    let l = 1 / (Math.sqrt(ax * ax + ay * ay + az * az) + 1e-12)
    ax *= l; ay *= l; az *= l
    let nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx
    l = 1 / (Math.sqrt(nx * nx + ny * ny + nz * nz) + 1e-12)
    nx *= l; ny *= l; nz *= l
    const o = this.out9
    o[0] = ax; o[1] = ay; o[2] = az
    o[3] = ny * az - nz * ay; o[4] = nz * ax - nx * az; o[5] = nx * ay - ny * ax
    o[6] = nx; o[7] = ny; o[8] = nz
    return o
  }

  /** `air(x, y, z)` is the speed of the air in m/s at a point; dir is horizontal. */
  step(dt: number, dirX: number, dirZ: number, air: (x: number, y: number, z: number) => number) {
    this.spare = Math.min(this.spare + dt, 1 / 20)
    while (this.spare >= 1 / 60) {
      this.spare -= 1 / 60
      this.tick(1 / 60, dirX, dirZ, air)
    }
    this.writeBones()
  }

  /** Something struck the cloth: hail, or a hand. */
  strike(x: number, y: number, z: number, radius: number, vx: number, vy: number, vz: number) {
    for (let i = 0; i < this.n; i++) {
      const dx = this.x[i * 3] - x, dy = this.x[i * 3 + 1] - y, dz = this.x[i * 3 + 2] - z
      const w = Math.exp(-(dx * dx + dy * dy + dz * dz) / (radius * radius)) * (1 - this.hold[i])
      if (w < 0.02) continue
      this.v[i * 3] += vx * w; this.v[i * 3 + 1] += vy * w; this.v[i * 3 + 2] += vz * w
    }
  }

  private tick(dt: number, dirX: number, dirZ: number, air: (x: number, y: number, z: number) => number) {
    const { x, p, v, f, n, tris } = this
    this.phase += dt
    f.fill(0)
    const time = this.phase * this.beat
    for (let t = 0; t < tris.length; t += 3) {
      const a = tris[t] * 3, b = tris[t + 1] * 3, c = tris[t + 2] * 3
      const ux = x[b] - x[a], uy = x[b + 1] - x[a + 1], uz = x[b + 2] - x[a + 2]
      const wx = x[c] - x[a], wy = x[c + 1] - x[a + 1], wz = x[c + 2] - x[a + 2]
      const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx
      const l = Math.sqrt(nx * nx + ny * ny + nz * nz) + 1e-12
      const cx = (x[a] + x[b] + x[c]) / 3, cy = (x[a + 1] + x[b + 1] + x[c + 1]) / 3, cz = (x[a + 2] + x[b + 2] + x[c + 2]) / 3
      // Flutter: eddies a hand wide, shed faster as the air speeds up.
      // The stream itself comes in shoves, a second or so apart.
      const shove = 1 + 0.20 * Math.sin(time * 5.1 + cy * 1.1) + 0.14 * Math.sin(time * 8.3 + cx * 2.0 + 1.3)
      const s = air(cx, cy, cz) * FELT * shove
      const eddy = Math.sin(cy * 17 + this.phase * (3 + s * 1.5)) * Math.sin(cx * 13 - cz * 15 + this.phase * (2.2 + s * 1.1))
      // Cloth facing downstream sits in the wearer's lee.
      const facing = (nx * dirX + nz * dirZ) / l
      const lee = facing > 0 ? 1 - 0.62 * facing : 1
      const speed = s * lee * (1 + eddy * 0.42)
      const rx = dirX * speed - (v[a] + v[b] + v[c]) / 3
      const ry = s * 0.10 * eddy - (v[a + 1] + v[b + 1] + v[c + 1]) / 3
      const rz = dirZ * speed - (v[a + 2] + v[b + 2] + v[c + 2]) / 3
      const q = (nx * rx + ny * ry + nz * rz) / l
      // 0.5 * air density * area * |q| q, shared by three points
      let g = 0.5 * 1.2 * 0.5 * (Math.abs(q) + 0.8) * q / 3
      // Cloth lying along the stream is not left alone by it: waves run down it
      // from the edge that meets the wind, as on a flag, and grow toward the hem.
      // The lee side is drawn outward by the low pressure behind the wearer.
      const hem = Math.min(1, Math.max(0, (1.04 - cy) * 2.4)) * this.loose[t / 3]
      const free = Math.min(1, Math.max(0, (1.46 - cy) * 1.5)) * this.loose[t / 3]
      const along = cx * dirX + cz * dirZ
      const wave = Math.sin(along * 14 - time * (9 + s * 1.15) + cy * 3.1) + 0.55 * Math.sin(along * 8 + cy * 9 + time * (6 + s * 0.8))
      g += 0.5 * 1.2 * s * s * free * (0.46 * wave * (1 - 0.45 * Math.abs(facing)) + (0.16 + STREAM * hem) * Math.max(0, facing)) / 3
      g *= 1 + SPILL * hem * Math.min(1, s / 9)
      const gx = nx * g, gy = ny * g, gz = nz * g
      f[a] += gx; f[a + 1] += gy; f[a + 2] += gz
      f[b] += gx; f[b + 1] += gy; f[b + 2] += gz
      f[c] += gx; f[c + 1] += gy; f[c + 2] += gz
    }
    const h = dt / SUBSTEPS
    const damp = Math.exp(-h * 1.6)
    const top = 9
    for (let s = 0; s < SUBSTEPS; s++) {
      for (let i = 0; i < n * 3; i += 3) {
        // The cage was cut at rest under gravity, so gravity only acts on what
        // has moved: this keeps the drape the tailor left.
        const im = this.invMass
        v[i] = (v[i] + f[i] * im * h) * damp
        v[i + 1] = (v[i + 1] + f[i + 1] * im * h) * damp
        v[i + 2] = (v[i + 2] + f[i + 2] * im * h) * damp
        const sp = Math.sqrt(v[i] * v[i] + v[i + 1] * v[i + 1] + v[i + 2] * v[i + 2])
        if (sp > top) { const k = top / sp; v[i] *= k; v[i + 1] *= k; v[i + 2] *= k }
        p[i] = x[i] + v[i] * h
        p[i + 1] = x[i + 1] + v[i + 1] * h
        p[i + 2] = x[i + 2] + v[i + 2] * h
      }
      this.settle(h)
      this.solve()
      for (let i = 0; i < n * 3; i++) {
        v[i] = (p[i] - x[i]) / h
        x[i] = p[i]
      }
    }
  }

  /** Pendulum pull back to the hanging shape, and the neck that carries it. */
  private settle(h: number) {
    const { p, rest, hold, cord, n } = this
    for (let i = 0; i < n; i++) {
      const k = i * 3
      const dx = rest[k] - p[k], dy = rest[k + 1] - p[k + 1], dz = rest[k + 2] - p[k + 2]
      const below = Math.max(0.12, 1.5 - rest[k + 1])
      // Past a hand and a half of travel the rest of the garment is being lifted
      // too, and says so. A sleeve has less to give: there is an arm in it.
      // A hem has the most to give, and at gale it takes it.
      const hem = Math.min(1, Math.max(0, (1.0 - rest[k + 1]) * 2.6)) * (1 - this.arm[i])
      const far = Math.max(0, Math.sqrt(dx * dx + dy * dy + dz * dz) - 0.16 - HEM_SLACK * hem + 0.08 * this.arm[i]) * (26 - 14 * hem + 40 * this.arm[i])
      const w = Math.min(1, (GRAVITY / below) * h * h * (1.15 - HEM_EASE * hem + 0.8 * this.arm[i] + far)) + hold[i] * 0.4 + cord[i]
      p[k] += dx * w; p[k + 1] += dy * w; p[k + 2] += dz * w
    }
  }

  private solve() {
    const { p, links, linkLen, linkSoft, battens, battenLen, pairs, pairLen } = this
    for (let i = 0, k = 0; i < linkLen.length; i++, k += 2) {
      const a = links[k] * 3, b = links[k + 1] * 3
      const dx = p[b] - p[a], dy = p[b + 1] - p[a + 1], dz = p[b + 2] - p[a + 2]
      const d = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1e-12
      let w = linkSoft[i]
      if (i < this.stretchCount && d < linkLen[i]) w = 0.45 // cloth resists pulling far more than pushing
      const c = ((d - linkLen[i]) / d) * 0.5 * w
      p[a] += dx * c; p[a + 1] += dy * c; p[a + 2] += dz * c
      p[b] -= dx * c; p[b + 1] -= dy * c; p[b + 2] -= dz * c
    }
    // A batten only pushes. Pulling is the edges' business.
    for (let i = 0; i < battenLen.length; i++) {
      const a = battens[i * 2] * 3, b = battens[i * 2 + 1] * 3
      const dx = p[b] - p[a], dy = p[b + 1] - p[a + 1], dz = p[b + 2] - p[a + 2]
      const d = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1e-12
      if (d >= battenLen[i]) continue
      const c = ((d - battenLen[i]) / d) * 0.5 * this.battenSoft
      p[a] += dx * c; p[a + 1] += dy * c; p[a + 2] += dz * c
      p[b] -= dx * c; p[b + 1] -= dy * c; p[b + 2] -= dz * c
    }
    for (let i = 0; i < pairLen.length; i++) {
      const a = pairs[i * 2] * 3, b = pairs[i * 2 + 1] * 3
      const dx = p[b] - p[a], dy = p[b + 1] - p[a + 1], dz = p[b + 2] - p[a + 2]
      const d = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1e-12
      const c = ((d - pairLen[i]) / d) * 0.5
      p[a] += dx * c; p[a + 1] += dy * c; p[a + 2] += dz * c
      p[b] -= dx * c; p[b + 1] -= dy * c; p[b + 2] -= dz * c
    }
    this.keepLayers()
    const { x, n, capIndex, capRadius, armCap, armSide } = this
    for (let i = 0; i < n; i++) {
      const k = i * 3
      if (armCap[i] >= 0) {
        const c = WEARER[armCap[i]]
        const [qx, qy, qz, t] = this.fromAxis(c, p, k)
        const sx = armSide[k], sy = armSide[k + 1], sz = armSide[k + 2]
        const d = qx * sx + qy * sy + qz * sz - 0.8 * (c[6] * (1 - t) + c[7] * t)
        if (d < 0) { p[k] -= sx * d; p[k + 1] -= sy * d; p[k + 2] -= sz * d }
      }
      for (let q = 0; q < NEAR; q++) {
        const c = WEARER[capIndex[i * NEAR + q]]
        const ax = c[3] - c[0], ay = c[4] - c[1], az = c[5] - c[2]
        let qx = p[k] - c[0], qy = p[k + 1] - c[1], qz = p[k + 2] - c[2]
        const t = Math.min(1, Math.max(0, (qx * ax + qy * ay + qz * az) / (ax * ax + ay * ay + az * az)))
        qx -= ax * t; qy -= ay * t; qz -= az * t
        const l = Math.sqrt(qx * qx + qy * qy + qz * qz) + 1e-12
        const d = l - (c[6] * (1 - t) + c[7] * t) - capRadius[i * NEAR + q]
        if (d >= 0) continue
        const nx = qx / l, ny = qy / l, nz = qz / l
        p[k] -= nx * d; p[k + 1] -= ny * d; p[k + 2] -= nz * d
        const mx = p[k] - x[k], my = p[k + 1] - x[k + 1], mz = p[k + 2] - x[k + 2]
        const m = mx * nx + my * ny + mz * nz
        p[k] -= (mx - m * nx) * 0.35; p[k + 1] -= (my - m * ny) * 0.35; p[k + 2] -= (mz - m * nz) * 0.35
      }
    }
  }

  private readonly off4: [number, number, number, number] = [0, 0, 0, 0]

  /** From the axis of a capsule out to a point, square to it; then how far along. */
  private fromAxis(c: readonly number[], at: Float32Array, k: number): [number, number, number, number] {
    const ax = c[3] - c[0], ay = c[4] - c[1], az = c[5] - c[2]
    const qx = at[k] - c[0], qy = at[k + 1] - c[1], qz = at[k + 2] - c[2]
    const t = (qx * ax + qy * ay + qz * az) / (ax * ax + ay * ay + az * az)
    const o = this.off4
    o[0] = qx - ax * t; o[1] = qy - ay * t; o[2] = qz - az * t; o[3] = Math.min(1, Math.max(0, t))
    return o
  }

  private writeBones() {
    const { x, rest, bones, frame0: g, n } = this
    for (let i = 0; i < n; i++) {
      const f = this.readFrame(i, x)
      const o = i * 9
      // R = F * F0^T, rows of F0 being the rest frame
      const m00 = f[0] * g[o] + f[3] * g[o + 3] + f[6] * g[o + 6]
      const m01 = f[0] * g[o + 1] + f[3] * g[o + 4] + f[6] * g[o + 7]
      const m02 = f[0] * g[o + 2] + f[3] * g[o + 5] + f[6] * g[o + 8]
      const m10 = f[1] * g[o] + f[4] * g[o + 3] + f[7] * g[o + 6]
      const m11 = f[1] * g[o + 1] + f[4] * g[o + 4] + f[7] * g[o + 7]
      const m12 = f[1] * g[o + 2] + f[4] * g[o + 5] + f[7] * g[o + 8]
      const m20 = f[2] * g[o] + f[5] * g[o + 3] + f[8] * g[o + 6]
      const m21 = f[2] * g[o + 1] + f[5] * g[o + 4] + f[8] * g[o + 7]
      const m22 = f[2] * g[o + 2] + f[5] * g[o + 5] + f[8] * g[o + 8]
      let qx: number, qy: number, qz: number, qw: number
      const tr = m00 + m11 + m22
      if (tr > 0) {
        const s = Math.sqrt(tr + 1) * 2
        qw = s / 4; qx = (m21 - m12) / s; qy = (m02 - m20) / s; qz = (m10 - m01) / s
      } else if (m00 > m11 && m00 > m22) {
        const s = Math.sqrt(1 + m00 - m11 - m22) * 2
        qw = (m21 - m12) / s; qx = s / 4; qy = (m01 + m10) / s; qz = (m02 + m20) / s
      } else if (m11 > m22) {
        const s = Math.sqrt(1 + m11 - m00 - m22) * 2
        qw = (m02 - m20) / s; qx = (m01 + m10) / s; qy = s / 4; qz = (m12 + m21) / s
      } else {
        const s = Math.sqrt(1 + m22 - m00 - m11) * 2
        qw = (m10 - m01) / s; qx = (m02 + m20) / s; qy = (m12 + m21) / s; qz = s / 4
      }
      const k = i * 8, r = i * 3
      bones[k] = qx; bones[k + 1] = qy; bones[k + 2] = qz; bones[k + 3] = qw
      bones[k + 4] = x[r] - (m00 * rest[r] + m01 * rest[r + 1] + m02 * rest[r + 2])
      bones[k + 5] = x[r + 1] - (m10 * rest[r] + m11 * rest[r + 1] + m12 * rest[r + 2])
      bones[k + 6] = x[r + 2] - (m20 * rest[r] + m21 * rest[r + 1] + m22 * rest[r + 2])
      bones[k + 7] = 0
    }
    this.writeLayers()
  }
}
