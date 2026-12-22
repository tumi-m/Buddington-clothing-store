// FILE: src/world/wind.ts
// One wind for the whole place. The grass, the water, the rain and the garment
// all read the same field, so a gust can be watched crossing the meadow before
// it reaches the cloth. The GLSL and the TypeScript must stay the same formula.

import * as THREE from 'three'

/** The machine stands on the right, a few steps behind the garment, and blows
 *  left and toward the lens. Both are moved together by `placeMachine`. */
export const MACHINE = new THREE.Vector3(2.12, 0, -1.5)
export const WIND_DIR = new THREE.Vector2(-0.816, 0.578)
const AXLE = 1.18

export const windUniforms = {
  uTime: { value: 0 },
  /** x strength 0..1, y metres the gust pattern has travelled, z machine 0..1 */
  uWind: { value: new THREE.Vector3(0.3, 0, 0.3) },
  /** xy where the machine stands, zw which way it blows */
  uBlow: { value: new THREE.Vector4(MACHINE.x, MACHINE.z, WIND_DIR.x, WIND_DIR.y) },
}

/** How much room the picture has beside the garment: 0 on a phone, 1 on a desk.
 *  In eighths, so that dragging a window does not move the furniture. */
export function breadth(aspect: number): number {
  return Math.round(THREE.MathUtils.smoothstep(aspect, 1.25, 2.3) * 8) / 8
}

/** With no room beside the garment the machine stands behind its shoulder, and
 *  comes out along this line as the picture widens. Always aimed at the garment. */
const SPOT_WIDE = [2.12, -1.5] as const
const SPOT_TALL = [1.45, -1.7] as const
export function onMachineLine(x: number, z: number): number {
  const ax = SPOT_WIDE[0] - SPOT_TALL[0], az = SPOT_WIDE[1] - SPOT_TALL[1]
  const t = Math.min(1, Math.max(0, ((x - SPOT_TALL[0]) * ax + (z - SPOT_TALL[1]) * az) / (ax * ax + az * az)))
  return Math.hypot(x - SPOT_TALL[0] - ax * t, z - SPOT_TALL[1] - az * t)
}
export function placeMachine(room: number) {
  MACHINE.set(THREE.MathUtils.lerp(SPOT_TALL[0], SPOT_WIDE[0], room), 0, THREE.MathUtils.lerp(SPOT_TALL[1], SPOT_WIDE[1], room))
  WIND_DIR.set(-MACHINE.x, -MACHINE.z).normalize()
  windUniforms.uBlow.value.set(MACHINE.x, MACHINE.z, WIND_DIR.x, WIND_DIR.y)
}

export const WIND_GLSL = /* glsl */ `
  uniform float uTime;
  uniform vec3 uWind;
  uniform vec4 uBlow;
  #define WIND_DIR uBlow.zw
  float gustAt(vec2 p) {
    vec2 q = vec2(dot(p, WIND_DIR) - uWind.y, dot(p, vec2(-WIND_DIR.y, WIND_DIR.x)));
    float a = sin(q.x * 0.52 + 1.7 * sin(q.y * 0.31 + q.x * 0.11));
    float b = sin(q.x * 1.27 + q.y * 0.83 + 2.1);
    return clamp(0.5 + 0.36 * a + 0.16 * b, 0.0, 1.0);
  }
  float jetAt(vec2 p) {
    vec2 d = p - uBlow.xy;
    float along = dot(d, WIND_DIR);
    float across = dot(d, vec2(-WIND_DIR.y, WIND_DIR.x));
    float r = 0.55 + 0.20 * max(along, 0.0);
    return smoothstep(0.1, 0.9, along) * exp(-across * across / (r * r)) / (1.0 + 0.10 * max(along, 0.0));
  }
  /** 0 calm .. about 1.6 in the machine's stream at full power */
  float windAt(vec2 p) {
    return uWind.x * (0.30 + 0.95 * gustAt(p)) + uWind.z * jetAt(p) * 0.75;
  }
`

function gust(x: number, z: number): number {
  const s = windUniforms.uWind.value
  const qx = x * WIND_DIR.x + z * WIND_DIR.y - s.y
  const qy = -x * WIND_DIR.y + z * WIND_DIR.x
  const a = Math.sin(qx * 0.52 + 1.7 * Math.sin(qy * 0.31 + qx * 0.11))
  const b = Math.sin(qx * 1.27 + qy * 0.83 + 2.1)
  return Math.min(1, Math.max(0, 0.5 + 0.36 * a + 0.16 * b))
}

/** Air speed in m/s passing a point on the garment. With the machine
 *  at the mark on its dial it averages about 21 and gusts to 28. The Beaufort scale
 *  begins to say gale at 17.2. */
export function airspeed(x: number, y: number, z: number): number {
  const s = windUniforms.uWind.value
  const dx = x - MACHINE.x
  const dz = z - MACHINE.z
  const along = dx * WIND_DIR.x + dz * WIND_DIR.y
  const across = -dx * WIND_DIR.y + dz * WIND_DIR.x
  const r = 0.5 + 0.2 * Math.max(along, 0)
  const up = y - AXLE
  const jet = Math.exp(-(across * across + up * up) / (r * r))
  return s.x * (1.2 + 7.8 * gust(x, z)) + s.z * jet * (15 + 10.4 * gust(x * 2.3, z * 2.3))
}

let ambient = 0.2
let machine = 0

/** Eases toward the asked-for wind. A tunnel takes a moment to spin up. */
export function advanceWind(dt: number, target: number, weather: number) {
  const k = 1 - Math.exp(-dt * 1.6)
  machine += (target - machine) * k
  ambient += (Math.max(weather, target * 0.72) - ambient) * k
  windUniforms.uTime.value += dt
  const w = windUniforms.uWind.value
  w.x = ambient
  w.y += dt * (1.2 + ambient * 7.5)
  w.z = machine
}

/** Leaving the field switches the machine off. */
export function resetWind() {
  ambient = 0.2
  machine = 0
  windUniforms.uWind.value.set(ambient, windUniforms.uWind.value.y, machine)
}

export function machineSpeed(): number {
  return machine
}
