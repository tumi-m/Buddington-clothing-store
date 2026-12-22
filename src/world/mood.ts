// FILE: src/world/mood.ts
// Weather is a change of light first and particles second. Every value here is
// interpolated, never switched: a storm arrives, it is not selected.

import * as THREE from 'three'
import type { DayNight, Weather } from '../types'

export interface Mood {
  sun: THREE.Color
  zenith: THREE.Color
  horizon: THREE.Color
  haze: THREE.Color
  cloudLit: THREE.Color
  cloudDark: THREE.Color
  sunPower: number
  skyPower: number
  fog: number
  cloud: number
  wet: number
  snow: number
  rain: number
  snowfall: number
  hail: number
  stars: number
  lamp: number
  exposure: number
  wind: number
}

type Row = [
  sun: string, zenith: string, horizon: string, haze: string, lit: string, dark: string,
  sunPower: number, skyPower: number, fog: number, cloud: number,
]

const DAY: Record<Weather, Row> = {
  sunny: ['#ffcd96', '#2166b4', '#e9dcc0', '#cfcabb', '#fff4e2', '#a4acba', 14.0, 0.74, 0.0080, 0.12],
  windy: ['#ffdcb0', '#2f6599', '#d9dcd6', '#c0c8c9', '#fff8ec', '#8996a6', 11.8, 0.68, 0.008, 0.46],
  rain: ['#d3dbe0', '#5c6a74', '#a3adb0', '#98a2a5', '#aab3b6', '#515b63', 0.9, 0.86, 0.024, 0.98],
  snow: ['#e6ecf2', '#8b98a4', '#cdd4d8', '#c6ced3', '#dfe5e8', '#8a959e', 1.0, 1.2, 0.027, 0.92],
  hail: ['#efe6c4', '#3a4850', '#8f9a92', '#808d88', '#b0b8ab', '#333e45', 2.0, 0.80, 0.021, 1.0],
}

// A low cloud over a city is lit from below, so a wet night is less dark than a
// clear one, not more. It is what keeps the half the lamp cannot reach in view.
const NIGHT: Record<Weather, Row> = {
  sunny: ['#a9c3ee', '#07101f', '#1d2c44', '#18263c', '#54657f', '#0b1424', 1.5, 0.44, 0.0115, 0.36],
  windy: ['#a9c3ee', '#08111f', '#1c2a3f', '#172438', '#5a6a82', '#0a1220', 1.35, 0.44, 0.0105, 0.58],
  rain: ['#8fa5c4', '#121a2a', '#35425a', '#28344a', '#47546b', '#151d2b', 0.7, 0.72, 0.024, 0.98],
  snow: ['#a9bcd8', '#10182a', '#28344a', '#222d42', '#3d4a60', '#0f1726', 0.7, 0.42, 0.027, 0.9],
  hail: ['#93a8c4', '#0f1725', '#303d52', '#253145', '#414e63', '#121a27', 0.8, 0.72, 0.022, 1.0],
}

const COLOURS = ['sun', 'zenith', 'horizon', 'haze', 'cloudLit', 'cloudDark'] as const
const NUMBERS = [
  'sunPower', 'skyPower', 'fog', 'cloud', 'wet', 'snow', 'rain', 'snowfall', 'hail', 'stars', 'lamp', 'exposure', 'wind',
] as const

export function moodFor(weather: Weather, time: DayNight): Mood {
  const night = time === 'night'
  const r = (night ? NIGHT : DAY)[weather]
  const c = (i: 0 | 1 | 2 | 3 | 4 | 5) => new THREE.Color(r[i])
  return {
    sun: c(0), zenith: c(1), horizon: c(2), haze: c(3), cloudLit: c(4), cloudDark: c(5),
    sunPower: r[6], skyPower: r[7], fog: r[8], cloud: r[9],
    wet: weather === 'rain' ? 1 : weather === 'hail' ? 0.65 : 0,
    snow: weather === 'snow' ? 1 : 0,
    rain: weather === 'rain' ? 1 : weather === 'hail' ? 0.22 : 0,
    snowfall: weather === 'snow' ? 1 : 0,
    hail: weather === 'hail' ? 1 : 0,
    stars: night ? 1 - r[9] * 0.95 : 0,
    lamp: night ? 1 : 0,
    exposure: night ? 1.35 : weather === 'hail' ? 1.6 : weather === 'rain' ? 1.4 : weather === 'windy' ? 1.14 : 1,
    wind: weather === 'windy' ? 0.62 : weather === 'hail' ? 0.5 : weather === 'rain' ? 0.34 : 0.16,
  }
}

/** Toward the low sun: camera left and behind the garment. */
export const SUN_DIR = new THREE.Vector3(-0.62, 0.3, -0.72).normalize()

/** The same sun as the garment sees it, brought round to the side and a little in
 *  front: raking light finds the folds, and the shadow falls to the right across
 *  open ground, from feet the camera can see the place of. */
export const KEY_DIR = new THREE.Vector3(-0.69, 0.56, 0.44).normalize()

export const moodUniforms = {
  uSunDir: { value: SUN_DIR.clone() },
  uSun: { value: new THREE.Color() },
  uZenith: { value: new THREE.Color() },
  uHorizon: { value: new THREE.Color() },
  uHaze: { value: new THREE.Color() },
  uCloudLit: { value: new THREE.Color() },
  uCloudDark: { value: new THREE.Color() },
  uCloud: { value: 0 },
  uStars: { value: 0 },
  uSkyPower: { value: 1 },
  uSunPower: { value: 1 },
  uFog: { value: 0.01 },
  uWet: { value: 0 },
  uSnow: { value: 0 },
}

export const live: Mood = moodFor('sunny', 'day')
let started = false

/** Moves the live mood toward `to`. Returns how far there is still to go. */
export function advanceMood(to: Mood, dt: number): number {
  const jump = !started
  started = true
  const k = jump ? 1 : 1 - Math.exp(-dt * 1.1)
  let left = 0
  for (const n of COLOURS) {
    const a = live[n]
    const b = to[n]
    left = Math.max(left, Math.abs(a.r - b.r), Math.abs(a.g - b.g), Math.abs(a.b - b.b))
    a.lerp(b, k)
  }
  for (const n of NUMBERS) {
    // Water takes longer to dry than to fall; snow longer to melt than to lie.
    const slow = n === 'wet' || n === 'snow' ? (to[n] > live[n] ? 0.4 : 0.22) : 1.1
    const kk = jump ? 1 : 1 - Math.exp(-dt * slow)
    live[n] += (to[n] - live[n]) * kk
  }
  left = Math.max(left, Math.abs(live.sunPower - to.sunPower) * 0.2, Math.abs(live.cloud - to.cloud))
  const u = moodUniforms
  u.uSun.value.copy(live.sun)
  u.uZenith.value.copy(live.zenith)
  u.uHorizon.value.copy(live.horizon)
  u.uHaze.value.copy(live.haze)
  u.uCloudLit.value.copy(live.cloudLit)
  u.uCloudDark.value.copy(live.cloudDark)
  u.uCloud.value = live.cloud
  u.uStars.value = live.stars
  u.uSkyPower.value = live.skyPower
  u.uSunPower.value = live.sunPower
  u.uFog.value = live.fog
  u.uWet.value = live.wet
  u.uSnow.value = live.snow
  return left
}

export function resetMood() {
  started = false
}
