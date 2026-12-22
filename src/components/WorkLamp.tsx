// FILE: src/components/WorkLamp.tsx
// The one light at night, and you can see it: a location lamp on a stand,
// raking the garment from the right. It is a shoot; when it gets dark somebody
// carries one in. By day it is not there.

import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { live } from '../world/mood'
import { groundAt } from '../world/terrain'

const AT = new THREE.Vector3(1.8, 1.54, 0.34)
const AIM = new THREE.Vector3(0, 1.08, 0)
const WARM = '#ffdcb4'
/** Half the width of the frame the doors hang on. */
const HINGE = 0.13

/** Light scattering in the damp air round the lens. */
function halo() {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const g = c.getContext('2d')
  if (g) {
    const r = g.createRadialGradient(64, 64, 0, 64, 64, 64)
    r.addColorStop(0, 'rgba(255,255,255,1)')
    r.addColorStop(0.12, 'rgba(255,255,255,.42)')
    r.addColorStop(0.4, 'rgba(255,255,255,.09)')
    r.addColorStop(1, 'rgba(255,255,255,0)')
    g.fillStyle = r
    g.fillRect(0, 0, 128, 128)
  }
  return new THREE.CanvasTexture(c)
}

export function WorkLamp({ shadows }: { shadows: boolean }) {
  const light = useRef<THREE.SpotLight>(null)

  const parts = useMemo(() => {
    const steel = new THREE.MeshStandardMaterial({ color: '#565b61', metalness: 0.35, roughness: 0.5 })
    const spill = new THREE.MeshBasicMaterial({ color: WARM, toneMapped: true, vertexColors: true })
    const lens = new THREE.MeshBasicMaterial({ color: WARM, toneMapped: true })
    const glow = new THREE.SpriteMaterial({ map: halo(), color: WARM, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true })
    const root = new THREE.Group()
    const add = (g: THREE.BufferGeometry, m: THREE.Material, to: THREE.Object3D = root) => {
      const o = new THREE.Mesh(g, m)
      to.add(o)
      return o
    }
    const floor = groundAt(AT.x, AT.z)

    const head = new THREE.Group()
    head.position.copy(AT)
    head.lookAt(AIM)
    root.add(head)
    // A stepped housing with cooling ribs, turned on the light's own axis.
    const profile = [[0, -0.17], [0.07, -0.17], [0.085, -0.15], [0.085, -0.03], [0.118, 0], [0.128, 0.02], [0.128, 0.1], [0.115, 0.1]]
    add(new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), 36), steel, head).rotation.x = Math.PI / 2
    for (let i = 0; i < 5; i++) {
      const rib = add(new THREE.TorusGeometry(0.088, 0.004, 6, 32), steel, head)
      rib.position.z = -0.14 + i * 0.024
    }
    const glass = add(new THREE.CircleGeometry(0.112, 36), lens, head)
    glass.position.z = 0.092
    // A square frame on the round housing, and a barn door hinged on each side of
    // it, open. What they turn away from the beam is lit on its inner face.
    const frame = new THREE.Shape([[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, y]) => new THREE.Vector2(x * HINGE, y * HINGE)))
    frame.holes.push(new THREE.Path().absarc(0, 0, 0.112, 0, Math.PI * 2, true))
    add(new THREE.ExtrudeGeometry(frame, { depth: 0.012, bevelEnabled: false, curveSegments: 36 }), steel, head).position.z = 0.092
    for (let i = 0; i < 4; i++) {
      const side = new THREE.Group()
      side.rotation.z = (i * Math.PI) / 2
      head.add(side)
      const pin = add(new THREE.CylinderGeometry(0.006, 0.006, HINGE * 2, 10), steel, side)
      pin.rotation.z = Math.PI / 2
      pin.position.set(0, HINGE, 0.104)
      const hinge = new THREE.Group()
      hinge.position.set(0, HINGE, 0.104)
      hinge.rotation.x = i % 2 ? 1.02 : 0.9
      side.add(hinge)
      add(new THREE.BoxGeometry(HINGE * 1.9, 0.14, 0.004), steel, hinge).position.y = 0.07
      // Brightest beside the glass, and falling away from it.
      const face = new THREE.PlaneGeometry(HINGE * 1.86, 0.138, 1, 4)
      const y = face.attributes.position
      face.setAttribute('color', new THREE.Float32BufferAttribute(Array.from({ length: y.count }, (_, k) => {
        const near = 0.06 + 0.94 * Math.pow(0.5 - y.getY(k) / 0.138, 2)
        return [near, near, near]
      }).flat(), 3))
      add(face, spill, hinge).position.set(0, 0.07, 0.0025)
    }
    const yoke = add(new THREE.TorusGeometry(0.152, 0.009, 8, 28, Math.PI), steel, head)
    yoke.rotation.z = Math.PI
    // Stand: two stages, a clamp, three legs.
    const pole = (h0: number, h1: number, r: number) => {
      const o = add(new THREE.CylinderGeometry(r, r, h1 - h0, 14), steel)
      o.position.set(AT.x, (h0 + h1) / 2, AT.z)
    }
    pole(floor + 0.2, floor + 1.05, 0.016)
    pole(floor + 1.0, AT.y - 0.15, 0.011)
    const clamp = add(new THREE.CylinderGeometry(0.024, 0.024, 0.06, 14), steel)
    clamp.position.set(AT.x, floor + 1.04, AT.z)
    for (let i = 0; i < 3; i++) {
      const a = 0.5 + (i * Math.PI * 2) / 3
      const from = new THREE.Vector3(AT.x, floor + 0.62, AT.z)
      const foot = new THREE.Vector3(AT.x + Math.cos(a) * 0.46, floor + 0.01, AT.z + Math.sin(a) * 0.46)
      const leg = add(new THREE.CylinderGeometry(0.009, 0.009, from.distanceTo(foot), 10), steel)
      leg.position.copy(from).add(foot).multiplyScalar(0.5)
      leg.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), from.clone().sub(foot).normalize())
    }
    const bloom = new THREE.Sprite(glow)
    bloom.position.copy(AT).addScaledVector(AIM.clone().sub(AT).normalize(), 0.12)
    bloom.scale.setScalar(1.5)
    root.add(bloom)
    return { root, steel, spill, lens, glow }
  }, [])

  useEffect(() => () => {
    parts.root.traverse(o => { if (o instanceof THREE.Mesh) o.geometry.dispose() })
    parts.steel.dispose()
    parts.spill.dispose()
    parts.lens.dispose()
    parts.glow.map?.dispose()
    parts.glow.dispose()
  }, [parts])

  useFrame(() => {
    // It arrives once it is dark enough to need it.
    const on = Math.max(0, (live.lamp - 0.35) / 0.65)
    parts.root.visible = on > 0
    parts.lens.color.set(WARM).multiplyScalar(on * 9)
    parts.spill.color.set(WARM).multiplyScalar(on * 1.1)
    parts.glow.opacity = on * 0.62
    const l = light.current
    if (!l) return
    l.intensity = on * on * 17
    l.shadow.autoUpdate = on > 0
    l.target.position.copy(AIM)
    l.target.updateMatrixWorld()
  })

  return (
    <group>
      <primitive object={parts.root} />
      <spotLight
        ref={light}
        position={AT}
        angle={0.52}
        penumbra={0.85}
        decay={2}
        distance={16}
        color={WARM}
        intensity={0}
        castShadow={shadows}
        shadow-mapSize={[1024, 1024]}
        shadow-camera-near={0.3}
        shadow-camera-far={9}
        shadow-bias={-0.0006}
        shadow-normalBias={0.02}
        shadow-radius={3}
      />
    </group>
  )
}
