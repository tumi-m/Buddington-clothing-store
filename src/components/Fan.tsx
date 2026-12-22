// FILE: src/components/Fan.tsx
// The wind machine: a film-set location fan, because this is a shoot. Its
// blades turn at the speed the wind field says they should.

import { useEffect, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { moodUniforms } from '../world/mood'
import { MACHINE, machineSpeed, WIND_DIR } from '../world/wind'

export function Fan() {
  const [scene, setScene] = useState<THREE.Group | null>(null)
  const blades = useRef<THREE.Object3D | null>(null)
  const head = useRef<THREE.Object3D | null>(null)

  useEffect(() => {
    let live = true
    new GLTFLoader().loadAsync('/world/windmachine.glb').then(g => {
      if (!live) return
      g.scene.traverse(o => {
        if (!(o instanceof THREE.Mesh)) return
        o.castShadow = o.receiveShadow = true
        const m = o.material as THREE.MeshStandardMaterial
        m.onBeforeCompile = s => {
          s.uniforms.uWet = moodUniforms.uWet
          s.fragmentShader = s.fragmentShader
            .replace('#include <common>', '#include <common>\nuniform float uWet;')
            .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, roughnessFactor * .45, uWet); diffuseColor.rgb *= mix(1., .8, uWet);')
        }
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
    // A machine this size shivers on its stand at full power.
    if (head.current) head.current.rotation.z = Math.sin(clock.elapsedTime * 47) * 0.0016 * s * s
  })

  if (!scene) return null
  return (
    <primitive
      object={scene}
      position={[MACHINE.x, 0, MACHINE.z]}
      rotation={[0, Math.atan2(WIND_DIR.y, -WIND_DIR.x), 0]}
    />
  )
}
