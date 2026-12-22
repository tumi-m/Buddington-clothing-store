// FILE: src/components/Scene.tsx
// The shoot: a garment standing in a field, a wind machine at the edge of the
// frame, and the weather. Composition only; each part owns its own craft.

import { useEffect, useMemo, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import type { MutableRefObject } from 'react'
import { ClothMesh } from './ClothMesh'
import { Fan } from './Fan'
import { FlightRig, restDistance, restTarget } from './FlightRig'
import { Nature } from './Nature'
import { SkyDome } from './SkyDome'
import { WeatherParticles } from './WeatherParticles'
import { WorkLamp } from './WorkLamp'
import { clock } from '../world/clock'
import { advanceMood, KEY_DIR, live, moodFor, resetMood } from '../world/mood'
import { advanceWind, airspeed, breadth, placeMachine, resetWind } from '../world/wind'
import type { DayNight, Weather } from '../types'

export interface SceneProps {
  windStrength: number
  weather: Weather
  dayNight: DayNight
  garment: string
  /** Raised to ask again for a garment that did not arrive. */
  attempt: number
  quality: 'high' | 'low'
  flightProgress: MutableRefObject<number>
  flightActive: boolean
  /** False under reduced motion until the visitor asks for wind. */
  moving: boolean
  /** Air speed at the garment in m/s, written every frame. */
  gauge: MutableRefObject<number>
  onReady: () => void
  onError: (id: string) => void
}

export function Scene(p: SceneProps) {
  const { scene, size } = useThree()
  const sun = useRef<THREE.DirectionalLight>(null)
  const goal = useMemo(() => moodFor(p.weather, p.dayNight), [p.weather, p.dayNight])
  const fog = useMemo(() => new THREE.FogExp2('#ffffff', 0.01), [])

  useEffect(() => {
    scene.fog = fog
    return () => { scene.fog = null; resetMood(); resetWind() }
  }, [scene, fog])

  // Everything downstream reads this frame's wind and light, so it goes first.
  useFrame(({ gl, camera }, dt) => {
    if (import.meta.env.DEV) Object.assign(clock, { gl, camera, scene })
    const d = Math.min(dt, 0.05)
    for (let i = 0; i < clock.steps; i++) {
      advanceMood(goal, d)
      advanceWind(p.moving ? d : 0, p.windStrength, live.wind)
    }
    p.gauge.current = p.moving ? airspeed(0, 1.1, 0) : 0
    fog.color.copy(live.haze).multiplyScalar(live.skyPower)
    fog.density = live.fog
    gl.toneMappingExposure = live.exposure
    // Under cloud the whole sky is the lamp, not one corner of it.
    scene.environmentIntensity = 1 + 1.15 * live.cloud * live.cloud
    const over = 1 - 0.88 * live.cloud * live.cloud
    if (sun.current) {
      sun.current.color.copy(live.sun)
      sun.current.intensity = live.sunPower * Math.max(over, 0.12)
    }
  }, 0)

  const aspect = size.width / size.height
  const room = breadth(aspect)
  useMemo(() => placeMachine(room), [room])
  const target = useMemo(() => new THREE.Vector3(...restTarget(aspect)), [aspect])
  const reach = restDistance(aspect)
  const map = p.quality === 'high' ? 2048 : 1024

  return (
    <>
      <SkyDome detail={p.quality === 'high' ? 5 : 4} />
      {/* Keyed on the map size: three keeps the first shadow texture it makes, so
          resizing in place draws the shadow into one corner and loses it. */}
      <directionalLight
        key={map}
        ref={sun}
        position={[KEY_DIR.x * 14, KEY_DIR.y * 14, KEY_DIR.z * 14]}
        castShadow
        shadow-mapSize={[map, map]}
        shadow-camera-left={-5}
        shadow-camera-right={5}
        shadow-camera-top={3.4}
        shadow-camera-bottom={-3.4}
        shadow-camera-near={2}
        shadow-camera-far={30}
        shadow-bias={-0.0004}
        shadow-normalBias={0.018}
        shadow-radius={1.8}
      />
      <WorkLamp shadows={p.quality === 'high'} />
      <Nature quality={p.quality} />
      <Fan room={room} />
      <ClothMesh garment={p.garment} attempt={p.attempt} moving={p.moving} onReady={p.onReady} onError={p.onError} />
      <WeatherParticles quality={p.quality} />
      <FlightRig progress={p.flightProgress} enabled={p.flightActive} />
      {!p.flightActive && (
        <OrbitControls
          target={target}
          enablePan={false}
          enableDamping
          dampingFactor={0.06}
          rotateSpeed={0.45}
          zoomSpeed={0.5}
          minDistance={reach * 0.52}
          maxDistance={reach * 1.5}
          minAzimuthAngle={-0.95}
          maxAzimuthAngle={0.95}
          minPolarAngle={1.2}
          maxPolarAngle={1.62}
        />
      )}
    </>
  )
}

