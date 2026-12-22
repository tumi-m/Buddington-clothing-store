// FILE: src/components/ClothMesh.tsx
// The garment, worn by nobody. Its wearer is a set of capsules the cloth can
// feel and the camera cannot see.

import { useEffect, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import type { ThreeEvent } from '@react-three/fiber'
import * as THREE from 'three'
import { clock } from '../world/clock'
import { ClothSim } from '../world/clothSim'
import { loadGarment } from '../world/garmentAsset'
import { garmentMaterials, loadPrint } from '../world/garmentMaterial'
import type { GarmentMaterials } from '../world/garmentMaterial'
import { live } from '../world/mood'
import { sampleFor } from '../world/samples'
import { airspeed, WIND_DIR } from '../world/wind'

interface Worn {
  id: string
  mesh: THREE.Mesh
  sim: ClothSim
  tex: THREE.DataTexture
  mat: GarmentMaterials
  /** seconds since it began to arrive, or to leave */
  t: number
  leaving: boolean
}

const CHANGE_S = 0.95

async function dress(id: string): Promise<Worn> {
  const s = sampleFor(id)
  const [asset, print] = await Promise.all([loadGarment(s.file), s.dazzle ? loadPrint() : null])
  const sim = new ClothSim(asset, s.cloth)
  const tex = new THREE.DataTexture(sim.bones as Float32Array<ArrayBuffer>, 2, sim.n, THREE.RGBAFormat, THREE.FloatType)
  tex.needsUpdate = true
  const mat = garmentMaterials(s, tex, print)
  const mesh = new THREE.Mesh(asset.geometry, mat.surface)
  mesh.customDepthMaterial = mat.shadow
  mesh.castShadow = mesh.receiveShadow = true
  mesh.frustumCulled = false
  mat.edge.value = -1
  mat.cut.value = 0.002
  return { id, mesh, sim, tex, mat, t: 0, leaving: false }
}

function undress(w: Worn) {
  w.mesh.removeFromParent()
  w.mat.dispose()
  w.tex.dispose()
}

interface ClothMeshProps {
  garment: string
  attempt: number
  /** False holds the cloth still: for reduced motion. */
  moving: boolean
  onReady?: () => void
  /** The piece could not be fetched. What was on show stays on show. */
  onError?: (id: string) => void
}

export function ClothMesh({ garment, attempt, moving, onReady, onError }: ClothMeshProps) {
  const root = useRef<THREE.Group>(null)
  const worn = useRef<Worn[]>([])
  // Under reduced motion one piece simply takes the place of the last.
  const [cutTo] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const ready = useRef(onReady)
  const error = useRef(onError)
  ready.current = onReady
  error.current = onError

  useEffect(() => {
    let current = true
    // Back to the piece still standing here, after another failed to come.
    if (worn.current.some(w => w.id === garment && !w.leaving)) { ready.current?.(); return }
    dress(garment).then(w => {
      if (!current || !root.current) return undress(w)
      for (const o of worn.current) if (!o.leaving) {
        o.leaving = true
        o.t = 0
        o.mat.edge.value = 1
      }
      // Nothing to change out of: simply be there.
      if (worn.current.length === 0) { w.t = CHANGE_S; w.mat.cut.value = 0 }
      worn.current.push(w)
      root.current.add(w.mesh)
      ready.current?.()
    }).catch(() => {
      if (current) error.current?.(garment)
    })
    return () => { current = false }
  }, [garment, attempt])

  useEffect(() => () => {
    worn.current.forEach(undress)
    worn.current = []
  }, [])

  useFrame((_, dt) => {
    const step = Math.min(dt, 0.05)
    for (const w of [...worn.current]) {
      // The change keeps to the clock even where the frames do not.
      w.t += cutTo ? CHANGE_S : Math.min(dt, 0.25) * clock.steps
      const k = Math.min(1, w.t / CHANGE_S)
      w.mat.cut.value = k >= 1 && !w.leaving ? 0 : Math.max(0.002, k)
      if (w.leaving && k >= 1) {
        undress(w)
        worn.current = worn.current.filter(o => o !== w)
        continue
      }
      if (!moving) continue
      if (live.hail > 0.2 && Math.random() < live.hail * step * 34) {
        const a = Math.random() * 6.28
        w.sim.strike(Math.cos(a) * 0.24, 0.6 + Math.random() * 0.95, Math.sin(a) * 0.16, 0.075, -0.4 - Math.random() * 0.7, -1.1, -Math.sin(a) * 1.1)
      }
      for (let i = 0; i < clock.steps; i++) w.sim.step(step, WIND_DIR.x, WIND_DIR.y, airspeed)
      w.tex.needsUpdate = true
    }
  })

  const lastPoint = useRef<THREE.Vector3 | null>(null)
  const brush = (e: ThreeEvent<PointerEvent>) => {
    const was = lastPoint.current
    lastPoint.current = e.point.clone()
    if (!was || !moving) return
    const d = e.point.clone().sub(was)
    if (d.length() > 0.3) return
    // A hand passing along the cloth, pressing in a little as it goes.
    d.multiplyScalar(9).clampLength(0, 1.5).addScaledVector(e.ray.direction, 0.35)
    for (const w of worn.current) w.sim.strike(e.point.x, e.point.y, e.point.z, 0.13, d.x, d.y, d.z)
  }

  return (
    <group>
      <group ref={root} />
      <mesh position={[0, 1.02, 0]} scale={[1, 1, 0.55]} onPointerMove={brush} onPointerOut={() => { lastPoint.current = null }}>
        <capsuleGeometry args={[0.27, 0.62, 4, 12]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} colorWrite={false} />
      </mesh>
    </group>
  )
}
