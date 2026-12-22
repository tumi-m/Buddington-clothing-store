// FILE: src/components/Fauna.tsx
// Hippos in the vlei and Nguni on the bank. Both belong here: hippos were
// brought back to Rondevlei in 1981, and Nguni are the cattle of the south.
// They are found, not presented: at a distance, partly hidden, getting on.

import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { persist } from '../world/persist'
import { moodUniforms } from '../world/mood'
import { groundAt, WATER } from '../world/terrain'

type Placed = { node: string; at: [number, number]; turn: number; size: number; hide?: 'a' | 'b' | 'c' }

const HIPPOS: Placed[] = [
  { node: 'hippo_rest', at: [-4.6, -20.5], turn: 0.35, size: 1 },
  { node: 'hippo_rest', at: [-8.4, -24.5], turn: -0.5, size: 0.92 },
  { node: 'hippo_rest', at: [-6.6, -29], turn: 2.6, size: 0.8 },
  { node: 'hippo_bank', at: [-17.5, -5.4], turn: 0.5, size: 1 },
]

const CATTLE: Placed[] = [
  { node: 'nguni_stand', at: [-5.4, -8.7], turn: -0.75, size: 1, hide: 'b' },
  { node: 'nguni_graze', at: [12.5, -12.6], turn: 0.2, size: 0.95, hide: 'c' },
  { node: 'nguni_stand', at: [-14, 1.5], turn: 5.6, size: 1, hide: 'c' },
]

/** Where they stand, so that nothing is planted in front of them. */
export const HERD: readonly (readonly [number, number])[] = CATTLE.slice(0, 2).map(c => c.at)

function useModel(url: string) {
  const [scene, setScene] = useState<THREE.Group | null>(null)
  useEffect(() => {
    let live = true
    persist(() => new GLTFLoader().loadAsync(url)).then(g => { if (live) setScene(g.scene) }).catch(() => undefined)
    return () => { live = false }
  }, [url])
  return scene
}

/** Damp hide, and a waterline that darkens what has just come up. */
function weathered(m: THREE.Material, waterline: boolean): THREE.Material {
  if (!(m instanceof THREE.MeshStandardMaterial)) return m
  const c = m.clone()
  c.onBeforeCompile = s => {
    Object.assign(s.uniforms, { uWet: moodUniforms.uWet, uSnow: moodUniforms.uSnow })
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWorld; varying float vUp;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvWorld = (modelMatrix * vec4(transformed, 1.)).xyz; vUp = normalize(mat3(modelMatrix) * objectNormal).y;')
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWorld; varying float vUp; uniform float uWet, uSnow;')
      .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
        float wet = max(uWet, ${waterline ? `(1.0 - smoothstep(.05, .75, vWorld.y - ${WATER.toFixed(2)}))` : '0.'});
        roughnessFactor = mix(roughnessFactor, .22, wet * .8);
        diffuseColor.rgb *= mix(1., .62, wet);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.8, .84, .9), uSnow * smoothstep(.55, .9, vUp) * .5 * (1. - wet));`)
  }
  c.customProgramCacheKey = () => `fauna-${waterline}`
  return c
}

function Herd({ url, placed, water }: { url: string; placed: Placed[]; water: boolean }) {
  const scene = useModel(url)
  const refs = useRef<THREE.Object3D[]>([])
  const group = useMemo(() => {
    if (!scene) return null
    const g = new THREE.Group()
    refs.current = []
    const hides = new Map<string, THREE.Texture>()
    const hide = (k: string) => {
      let t = hides.get(k)
      if (!t) {
        t = new THREE.TextureLoader().load(`/world/nguni-hide-${k}.webp`)
        t.colorSpace = THREE.SRGBColorSpace
        t.flipY = false
        t.anisotropy = 4
        hides.set(k, t)
      }
      return t
    }
    for (const p of placed) {
      const src = scene.getObjectByName(p.node)
      if (!src) continue
      const o = src.clone(true)
      o.traverse(n => {
        if (!(n instanceof THREE.Mesh)) return
        n.castShadow = n.receiveShadow = true
        const m = weathered(n.material as THREE.Material, water)
        if (p.hide && m instanceof THREE.MeshStandardMaterial && !/horn|hoof|eye/i.test(m.name)) m.map = hide(p.hide)
        n.material = m
      })
      const wades = p.node === 'hippo_rest'
      o.position.set(p.at[0], wades ? WATER : groundAt(p.at[0], p.at[1]) - 0.03, p.at[1])
      o.rotation.set(0, p.turn, 0)
      o.scale.setScalar(p.size)
      o.userData = { y: o.position.y, wades, seed: p.at[0] * 1.7 }
      refs.current.push(o)
      g.add(o)
    }
    return g
  }, [scene, placed, water])

  useFrame(({ clock }) => {
    const t = clock.elapsedTime
    for (const o of refs.current) {
      const { y, wades, seed } = o.userData as { y: number; wades: boolean; seed: number }
      if (wades) {
        // Rises to breathe, sinks again. Mostly it does nothing.
        const breath = Math.sin(t * 0.21 + seed)
        o.position.y = y + Math.max(-0.1, breath * 0.07 - 0.03)
      } else {
        o.scale.y = o.scale.x * (1 + Math.sin(t * 1.5 + seed) * 0.0035)
      }
    }
  })
  return group ? <primitive object={group} /> : null
}

export function Fauna() {
  return (
    <>
      <Herd url="/world/hippo.glb" placed={HIPPOS} water />
      <Herd url="/world/nguni.glb" placed={CATTLE} water={false} />
    </>
  )
}
