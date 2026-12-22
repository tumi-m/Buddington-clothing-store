// FILE: src/components/FlightRig.tsx
// One take, following the wind in: off the mountain, across the water, through
// the grass, up to the machine, and to rest in front of the garment. The last
// pose is exactly where OrbitControls picks up, so the handover cannot be seen.

import { useLayoutEffect, useMemo, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { breadth } from '../world/wind'
import type { MutableRefObject } from 'react'
import { groundAt } from '../world/terrain'

interface FlightRigProps {
  /** Damped flight progress 0→1 (mutated per frame by useScrollFlight). */
  progress: MutableRefObject<number>
  /** While true the rig owns the camera; when it flips false the rig writes the
   *  resting pose once and goes quiet. */
  enabled: boolean
}

export const FLIGHT_CHAPTERS = 5
export const REST_FOV = 30
/** A little right of the garment where there is room for the machine beside it;
 *  on the garment itself where there is not. */
export function restTarget(aspect: number): [number, number, number] {
  const k = breadth(aspect)
  return [0.02 + 0.08 * k, 0.98 - 0.055 * k, 0]
}
/** Radians to the right of dead ahead. A tall picture looks from the left, so
 *  that the machine shows behind the garment's shoulder. */
const restAngle = (aspect: number) => -0.28 + 0.355 * breadth(aspect)
const LINGER = 0.34

/** Far enough back that both sleeves fit, on a phone as well, and that the frame
 *  holds the ground the shadow starts from. */
export function restDistance(aspect: number): number {
  const half = Math.tan(THREE.MathUtils.degToRad(REST_FOV / 2))
  return Math.max(3.62, 0.62 / (half * aspect))
}

export function restPosition(aspect: number): THREE.Vector3 {
  const d = restDistance(aspect)
  const a = restAngle(aspect)
  return new THREE.Vector3(restTarget(aspect)[0] + Math.sin(a) * d, 1.2, Math.cos(a) * d)
}

/** Settle in the middle of each chapter without ever running backwards. */
function chapterEase(p: number): number {
  const s = Math.min(1, Math.max(0, p)) * FLIGHT_CHAPTERS
  const i = Math.min(FLIGHT_CHAPTERS - 1, Math.floor(s))
  const c = s - i - 0.5
  return (i + (1 - LINGER) * (s - i) + LINGER * (4 * c * c * c + 0.5)) / FLIGHT_CHAPTERS
}

const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z)

export function FlightRig({ progress, enabled }: FlightRigProps) {
  const size = useThree(s => s.size)
  const aspect = size.width / size.height
  const wasEnabled = useRef(false)

  const path = useMemo(() => {
    const curve = (p: THREE.Vector3[]) => new THREE.CatmullRomCurve3(p, false, 'centripetal')
    return {
      at: curve([
        V(-7.5, 8.2, 19), V(-10.5, 5.0, 8.5), V(-7.4, 1.5, 5.4), V(-3.1, 0.42, 4.9), V(-1.55, 0.92, 2.95), restPosition(aspect),
      ]),
      to: curve([
        V(-10, 15.5, -52), V(-13, 5.4, -34), V(-5.6, 0.9, -10), V(0.1, 0.86, -0.9), V(0.75, 1.06, -0.7), V(...restTarget(aspect)),
      ]),
      fov: [46, 42, 40, 38, 36, REST_FOV],
    }
  }, [aspect])

  const at = useRef(new THREE.Vector3())
  const to = useRef(new THREE.Vector3())

  // With no flight to deliver it (reduced motion), or after a phone is turned,
  // the camera still has to be stood in the right place.
  const camera = useThree(s => s.camera)
  const flying = useRef(enabled)
  flying.current = enabled
  const room = breadth(aspect)
  const pose = useRef(aspect)
  pose.current = aspect
  useLayoutEffect(() => {
    if (flying.current) return
    camera.position.copy(restPosition(pose.current))
    camera.lookAt(...restTarget(pose.current))
  }, [camera, room])

  useFrame(({ camera }) => {
    if (!enabled && !wasEnabled.current) return
    const t = enabled ? chapterEase(progress.current) : 1
    wasEnabled.current = enabled
    path.at.getPoint(t, at.current)
    path.to.getPoint(t, to.current)
    // Skim the grass, never the soil under it.
    at.current.y = Math.max(at.current.y, groundAt(at.current.x, at.current.z) + 0.3)
    camera.position.copy(at.current)
    camera.lookAt(to.current)
    if (camera instanceof THREE.PerspectiveCamera) {
      const f = t * (path.fov.length - 1)
      const i = Math.min(path.fov.length - 2, Math.floor(f))
      camera.fov = THREE.MathUtils.lerp(path.fov[i], path.fov[i + 1], f - i)
      camera.updateProjectionMatrix()
    }
  })

  return null
}
