// FILE: src/components/Fan.tsx
// The wind machine: a film-set location fan, because this is a shoot. Its
// blades turn at the speed the wind field says they should.

import { useEffect, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { persist } from '../world/persist'
import { live as mood, moodUniforms } from '../world/mood'
import { MACHINE, machineSpeed, WIND_DIR } from '../world/wind'

/** What an eye sees of blades at speed: a dark, faintly banded disc. */
function blur(r0: number, r1: number) {
  const g = new THREE.RingGeometry(r0, r1, 96, 6)
  const p = g.attributes.position
  const c = new Float32Array(p.count * 4)
  for (let i = 0; i < p.count; i++) {
    const r = Math.hypot(p.getX(i), p.getY(i))
    const a = Math.atan2(p.getY(i), p.getX(i))
    const k = (r - r0) / (r1 - r0)
    const solid = 0.62 - 0.22 * k + 0.12 * Math.cos(a * 3 + k * 1.2)
    c.set([0.16, 0.165, 0.16, solid * (k > 0.98 ? 0 : 1)], i * 4)
  }
  g.setAttribute('color', new THREE.BufferAttribute(c, 4))
  const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({
    vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide, roughness: 0.55, opacity: 0,
  }))
  m.rotation.y = Math.PI / 2
  return m
}

export function Fan({ room }: { room: number }) {
  const [scene, setScene] = useState<THREE.Group | null>(null)
  const blades = useRef<THREE.Object3D | null>(null)
  const head = useRef<THREE.Object3D | null>(null)
  const spun = useRef<{ blade: THREE.MeshStandardMaterial; disc: THREE.MeshStandardMaterial } | null>(null)

  useEffect(() => {
    let live = true
    persist(() => new GLTFLoader().loadAsync('/world/windmachine.glb')).then(g => {
      if (!live) return
      g.scene.traverse(o => {
        if (!(o instanceof THREE.Mesh)) return
        o.castShadow = o.receiveShadow = true
        const turning = o.name.startsWith('blades')
        const m = (o.material as THREE.MeshStandardMaterial).clone()
        o.material = m
        m.onBeforeCompile = s => {
          Object.assign(s.uniforms, { uWet: moodUniforms.uWet, uSnow: moodUniforms.uSnow })
          s.vertexShader = s.vertexShader
            .replace('#include <common>', '#include <common>\nvarying float vUp; varying vec3 vOwn;')
            .replace('#include <project_vertex>', '#include <project_vertex>\nvUp = normalize(mat3(modelMatrix) * objectNormal).y; vOwn = (modelMatrix * vec4(transformed, 1.)).xyz;')
          s.fragmentShader = s.fragmentShader
            .replace('#include <common>', '#include <common>\nuniform float uWet, uSnow; varying float vUp; varying vec3 vOwn;')
            .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
              roughnessFactor = mix(roughnessFactor, roughnessFactor * .45, uWet); diffuseColor.rgb *= mix(1., .8, uWet);
              float cap = ${turning ? '0.' : 'uSnow * smoothstep(.52, .70, vUp + .10 * sin(vOwn.x * 31. + vOwn.z * 23.) * sin(vOwn.z * 47.))'};
              // And it has drifted against whatever stands in it.
              cap = max(cap, uSnow * (1. - smoothstep(.0, .045, vOwn.y - .035 - .03 * sin(vOwn.x * 17. + 1.) * sin(vOwn.z * 21.))));
              diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.80, .84, .90), cap); roughnessFactor = mix(roughnessFactor, .85, cap);`)
            .replace('#include <metalnessmap_fragment>', '#include <metalnessmap_fragment>\nmetalnessFactor *= 1. - cap;')
        }
        m.customProgramCacheKey = () => `machine-${turning}`
        if (!turning) return
        // Bright aluminium would take the eye off the garment.
        m.color.setScalar(0.34)
        m.transparent = true
        const box = new THREE.Box3().setFromBufferAttribute(o.geometry.attributes.position as THREE.BufferAttribute).applyMatrix4(o.matrix)
        const disc = blur(0.085, Math.max(box.max.y, box.max.z))
        o.parent?.add(disc)
        spun.current = { blade: m, disc: disc.material as THREE.MeshStandardMaterial }
      })
      blades.current = g.scene.getObjectByName('blades') ?? null
      head.current = g.scene.getObjectByName('head') ?? null
      setScene(g.scene)
    }).catch(() => undefined)
    return () => { live = false }
  }, [])

  useFrame(({ clock }, dt) => {
    const s = machineSpeed()
    if (blades.current) blades.current.rotation.x += Math.min(dt, 0.05) * s * 26
    if (spun.current) {
      const k = THREE.MathUtils.smoothstep(s, 0.10, 0.45)
      spun.current.disc.opacity = k
      spun.current.blade.opacity = 1 - 0.80 * k
      spun.current.blade.depthWrite = k < 0.5
    }
    // Lying snow takes its castors in.
    if (scene) scene.position.y = -0.03 * mood.snow
    // A machine this size shivers on its stand at full power.
    if (head.current) head.current.rotation.z = Math.sin(clock.elapsedTime * 47) * 0.0016 * s * s
  })

  if (!scene) return null
  return (
    <primitive
      key={room}
      object={scene}
      position={[MACHINE.x, 0, MACHINE.z]}
      rotation={[0, Math.atan2(WIND_DIR.y, -WIND_DIR.x), 0]}
    />
  )
}
