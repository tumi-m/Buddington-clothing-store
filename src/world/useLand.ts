// FILE: src/world/useLand.ts
// The distant land, shared by the sky and by its reflection in the water. The
// place is complete without it (haze to the horizon) until the pictures land.

import { useMemo } from 'react'
import * as THREE from 'three'
import { persist } from './persist'

type LandUniforms = {
  uFarA: { value: THREE.Texture }
  uFarL: { value: THREE.Texture }
  uNearA: { value: THREE.Texture }
  uNearL: { value: THREE.Texture }
  uLand: { value: number }
}

let shared: LandUniforms | null = null

function create(): LandUniforms {
  const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 0]), 1, 1)
  blank.needsUpdate = true
  const u: LandUniforms = {
    uFarA: { value: blank }, uFarL: { value: blank }, uNearA: { value: blank }, uNearL: { value: blank }, uLand: { value: 0 },
  }
  const load = (file: string, colour: boolean) => persist(() => new THREE.TextureLoader().loadAsync(`/world/${file}`)).then(t => {
    t.colorSpace = colour ? THREE.SRGBColorSpace : THREE.NoColorSpace
    t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping
    t.anisotropy = 4
    return t
  })
  Promise.all([
    load('far-albedo.webp', true), load('far-light.webp', false), load('near-albedo.webp', true), load('near-light.webp', false),
  ]).then(([a, b, c, d]) => {
    u.uFarA.value = a
    u.uFarL.value = b
    u.uNearA.value = c
    u.uNearL.value = d
    u.uLand.value = 1
  }).catch(() => {
    // The haze alone still reads as distance. Next visit, ask again.
    if (shared === u) shared = null
  })
  return u
}

export function useLand(): LandUniforms {
  const u = useMemo(() => (shared ??= create()), [])
  return u
}
