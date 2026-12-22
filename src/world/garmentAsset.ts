// FILE: src/world/garmentAsset.ts
// Loads a garment written by scripts/blender/export.py: a detailed mesh and the
// coarse cage it follows. Files are gzip inside; a host may also have already
// unzipped them on the way, so the bytes decide, not the headers.

import * as THREE from 'three'
import { persist } from './persist'

export interface GarmentAsset {
  geometry: THREE.BufferGeometry
  cage: Float32Array
  cageTris: Uint16Array
  /** Points held together by buttons or a zip. */
  pairs: Uint16Array
  /** 1 where the garment hangs from the wearer, 0 where it is free. */
  hold: Float32Array
  low: THREE.Vector3
  high: THREE.Vector3
}

interface Header {
  lo: [number, number, number]
  hi: [number, number, number]
  uv: [number, number, number]
  arrays: Record<string, [offset: number, rows: number, cols: number, type: string]>
}

async function bytes(url: string): Promise<ArrayBuffer> {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`Garment ${url}: ${res.status}`)
  const raw = await res.arrayBuffer()
  const head = new Uint8Array(raw, 0, 2)
  if (head[0] !== 0x1f || head[1] !== 0x8b) return raw
  if (typeof DecompressionStream === 'undefined') {
    // Safari before 16.4 and older Firefox.
    const { gunzipSync } = await import('three/examples/jsm/libs/fflate.module.js')
    return gunzipSync(new Uint8Array(raw)).slice().buffer
  }
  const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Response(stream).arrayBuffer()
}

/** Panels are cut mirrored, so their cage triangles face either way. The wind has
 *  to know the outside from the inside, and the detailed mesh does. */
function faceOutward(cage: Float32Array, tris: Uint16Array, g: THREE.BufferGeometry) {
  const normal = g.getAttribute('normal'), bone = g.getAttribute('aBone'), kind = g.getAttribute('aKind')
  const out = new Float32Array(cage.length)
  for (let i = 0; i < normal.count; i++) {
    if (kind.getX(i) !== 0) continue
    const b = bone.getX(i) * 3
    out[b] += normal.getX(i); out[b + 1] += normal.getY(i); out[b + 2] += normal.getZ(i)
  }
  for (let t = 0; t < tris.length; t += 3) {
    const a = tris[t] * 3, b = tris[t + 1] * 3, c = tris[t + 2] * 3
    const ux = cage[b] - cage[a], uy = cage[b + 1] - cage[a + 1], uz = cage[b + 2] - cage[a + 2]
    const wx = cage[c] - cage[a], wy = cage[c + 1] - cage[a + 1], wz = cage[c + 2] - cage[a + 2]
    const agree = (uy * wz - uz * wy) * (out[a] + out[b] + out[c])
      + (uz * wx - ux * wz) * (out[a + 1] + out[b + 1] + out[c + 1])
      + (ux * wy - uy * wx) * (out[a + 2] + out[b + 2] + out[c + 2])
    if (agree < 0) { const j = tris[t + 1]; tris[t + 1] = tris[t + 2]; tris[t + 2] = j }
  }
}

function parse(buf: ArrayBuffer): GarmentAsset {
  const view = new DataView(buf)
  if (view.getUint32(0) !== 0x42554444) throw new Error('Not a garment file')
  const size = view.getUint32(4, true)
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, size))) as Header
  const base = 8 + size
  const at = (name: string) => head.arrays[name]
  const u16 = (name: string) => new Uint16Array(buf, base + at(name)[0], at(name)[1] * at(name)[2])
  const u8 = (name: string) => new Uint8Array(buf, base + at(name)[0], at(name)[1] * at(name)[2])

  const n = at('position')[1]
  const q = u16('position')
  const position = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) {
    for (let k = 0; k < 3; k++) position[i * 3 + k] = head.lo[k] + (q[i * 4 + k] / 65535) * (head.hi[k] - head.lo[k])
  }
  const t = u16('uv')
  const uv = new Float32Array(n * 2)
  for (let i = 0; i < n * 2; i++) uv[i] = head.uv[i % 2] + (t[i] / 65535) * head.uv[2]

  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(position, 3))
  g.setAttribute('normal', new THREE.BufferAttribute(new Int8Array(buf, base + at('normal')[0], n * 4), 4, true))
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
  g.setAttribute('aBone', new THREE.BufferAttribute(u16('bones'), 4))
  g.setAttribute('aWeight', new THREE.BufferAttribute(u8('weights'), 4, true))
  g.setAttribute('aData', new THREE.BufferAttribute(u8('data'), 4, true))
  g.setAttribute('aKind', new THREE.BufferAttribute(u8('kind'), 4))
  g.setIndex(new THREE.BufferAttribute(u16('index'), 1))
  g.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 1, 0), 2.2)

  const hold = Float32Array.from(u8('hold'), v => v / 255)
  const cage = new Float32Array(buf.slice(base + at('cage')[0], base + at('cage')[0] + at('cage')[1] * 12))
  const cageTris = u16('cageTris').slice()
  faceOutward(cage, cageTris, g)
  return {
    geometry: g,
    cage,
    cageTris,
    pairs: u16('pairs'),
    hold,
    low: new THREE.Vector3(...head.lo),
    high: new THREE.Vector3(...head.hi),
  }
}

const cache = new Map<string, Promise<GarmentAsset>>()

export function loadGarment(file: string): Promise<GarmentAsset> {
  let p = cache.get(file)
  if (!p) {
    p = persist(() => bytes(`/garments/${file}.bin`)).then(parse)
    // A failed download may be retried; it must not be remembered as the answer.
    p.catch(() => cache.delete(file))
    cache.set(file, p)
  }
  return p
}
