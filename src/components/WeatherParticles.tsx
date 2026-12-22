// FILE: src/components/WeatherParticles.tsx
// Rain, snow and hail. All of it falls through the same wind as everything
// else, all of it fades in and out with the mood, and none of it is a square.

import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { live, moodUniforms } from '../world/mood'
import { seeded } from '../world/terrain'
import { WIND_DIR, windUniforms } from '../world/wind'

const COMMON_VERTEX = /* glsl */ `
  attribute vec4 aSeed;
  uniform vec3 uFall;      // distance fallen and drifted so far
  uniform vec3 uBox;
  uniform float uAmount;
  varying float vA; varying vec2 vQ;
  // The box travels with the lens and sits in front of it, so every drop
  // drawn is a drop that can be seen.
  vec3 ahead(float d) { return cameraPosition - vec3(viewMatrix[0][2], viewMatrix[1][2], viewMatrix[2][2]) * d; }
  vec3 wrap(vec3 at, vec3 c) { return mod(at - c + uBox * .5, uBox) - uBox * .5 + c; }
`

function streaks(count: number, seed: number) {
  const g = new THREE.InstancedBufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute([-1, 0, 0, 1, 0, 0, 1, 1, 0, -1, 1, 0], 3))
  g.setIndex([0, 1, 2, 0, 2, 3])
  const rnd = seeded(seed)
  const s = new Float32Array(count * 4)
  for (let i = 0; i < s.length; i++) s[i] = rnd()
  g.setAttribute('aSeed', new THREE.InstancedBufferAttribute(s, 4))
  g.instanceCount = count
  return g
}

function field(vertex: string, fragment: string, box: [number, number, number]) {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    uniforms: {
      uFall: { value: new THREE.Vector3() }, uBox: { value: new THREE.Vector3(...box) }, uAmount: { value: 0 },
      uVel: { value: new THREE.Vector3() }, uHaze: moodUniforms.uHaze, uSun: moodUniforms.uSun, uSkyPower: moodUniforms.uSkyPower,
      uSunPower: moodUniforms.uSunPower, uTime: windUniforms.uTime, uPx: { value: 1 / 900 },
    },
    vertexShader: COMMON_VERTEX + vertex,
    fragmentShader: fragment,
  })
}

const LIT = 'uniform vec3 uHaze, uSun; uniform float uSkyPower, uSunPower; varying float vA; varying vec2 vQ;'
const OUT = '\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n'

export function WeatherParticles({ quality }: { quality: 'high' | 'low' }) {
  const share = quality === 'high' ? 1 : 0.45
  const set = useMemo(() => {
    const rain = new THREE.Mesh(streaks(Math.round(8000 * share), 3), field(/* glsl */ `
      uniform vec3 uVel; uniform float uPx;
      void main() {
        vec3 c = ahead(3.7);
        vec3 at = wrap(aSeed.xyz * uBox + uFall * (.88 + .24 * aSeed.w), c);
        vec3 dir = normalize(uVel);
        float len = .26 + .42 * aSeed.w;
        vec3 p = at + dir * position.y * len;
        vec3 side = normalize(cross(dir, p - cameraPosition));
        float d = distance(at, cameraPosition);
        // never thinner than a pixel: trade width for opacity instead
        float w = max(.0011, d * uPx * .62);
        p += side * position.x * w;
        vQ = vec2(position.x, position.y);
        vA = uAmount * mix(.16, .62, aSeed.x * aSeed.x) * (.0011 / w * .7 + .3) * smoothstep(.35, 1.1, d) * (1. - smoothstep(4.6, 7.4, d)) * step(-.05, at.y);
        gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.);
      }`, `${LIT} void main() {
        float a = vA * (1. - vQ.x * vQ.x) * smoothstep(0., .25, vQ.y) * (1.0 - smoothstep(.55, 1., vQ.y));
        gl_FragColor = vec4(mix(uHaze, vec3(1.), .55) * uSkyPower * 1.5 + uSun * uSunPower * .05, a);${OUT}}`, [8, 5.5, 8]))

    const splash = new THREE.Mesh(streaks(Math.round(1500 * share), 9), field(/* glsl */ `
      uniform float uTime;
      void main() {
        float life = fract(uTime * (1.9 + aSeed.w) + aSeed.z * 9.);
        float turn = floor(uTime * (1.9 + aSeed.w) + aSeed.z * 9.);
        vec2 r = fract(aSeed.xy + turn * vec2(.754877, .569840));
        vec3 at = vec3((r.x - .5) * 9., .02, (r.y - .5) * 9. - .6);
        vec3 to = normalize(vec3(cameraPosition.x - at.x, 0., cameraPosition.z - at.z));
        vec3 side = vec3(to.z, 0., -to.x);
        float s = .012 + .022 * life;
        vec3 p = at + side * position.x * s + vec3(0., position.y * s * 1.5 * (1. - life * .4), 0.);
        vQ = position.xy; vA = uAmount * (1. - life) * .5;
        gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.);
      }`, `${LIT} void main() {
        float crown = (1.0 - smoothstep(.0, .22, abs(vQ.y - .25 - .55 * vQ.x * vQ.x))) ;
        gl_FragColor = vec4(uHaze * uSkyPower * 1.5, vA * crown);${OUT}}`, [9, 1, 9]))

    const snow = new THREE.Mesh(streaks(Math.round(6500 * share), 17), field(/* glsl */ `
      uniform float uTime, uPx;
      void main() {
        vec3 c = ahead(3.7);
        vec3 at = aSeed.xyz * uBox + uFall * (.65 + .7 * aSeed.w);
        at.x += sin(uTime * (.7 + aSeed.w) + aSeed.x * 40.) * .16;
        at.z += cos(uTime * (.5 + aSeed.y) + aSeed.z * 40.) * .16;
        at = wrap(at, c);
        float d = distance(at, cameraPosition);
        float size = mix(.0045, .0110, aSeed.w * aSeed.w);
        // Flakes near the lens are out of focus: larger, softer, fainter.
        float blur = .022 * max(0., 1.5 - d) * (.6 + aSeed.w);
        float r = max(size + blur, d * uPx * .7);
        vec4 v = viewMatrix * vec4(at, 1.);
        v.xy += vec2(position.x, position.y * 2. - 1.) * r;
        vQ = vec2(position.x, position.y * 2. - 1.);
        vA = uAmount * min(1., pow(size / r, 1.35) * 1.2) * smoothstep(.25, .7, d) * (1. - smoothstep(4.6, 7.4, d)) * step(0., at.y);
        gl_Position = projectionMatrix * v;
      }`, `${LIT} void main() {
        float a = (1.0 - smoothstep(.25, 1., length(vQ)));
        gl_FragColor = vec4(mix(uHaze, vec3(1.), .7) * uSkyPower * 1.15 + uSun * uSunPower * .08, a * vA);${OUT}}`, [8, 5.5, 8]))

    // Hail bounces, so its whole flight is written out: fall, strike, two hops.
    const hail = new THREE.Mesh(streaks(Math.round(2600 * share), 29), field(/* glsl */ `
      uniform float uTime, uPx; uniform vec3 uVel;
      void main() {
        float rate = .62 + .3 * aSeed.w;
        float k = uTime * rate + aSeed.z * 13.;
        float turn = floor(k), t = fract(k) / rate;
        vec2 r = fract(aSeed.xy + turn * vec2(.754877, .569840));
        vec2 land = vec2((r.x - .5) * 11., (r.y - .5) * 11. - .8);
        float fall = .62;
        vec3 at; vec3 streak = vec3(0.);
        if (t < fall) {
          float back = fall - t;
          at = vec3(land.x, back * 11., land.y) - vec3(uVel.x, 0., uVel.z) * back * .75;
          streak = normalize(vec3(uVel.x * .75, -11., uVel.z * .75)) * .11;
        } else {
          float u = t - fall, v0 = 2.1 + aSeed.w * 1.1, T1 = 2. * v0 / 9.81;
          vec2 out_ = (vec2(fract(aSeed.w * 91.), fract(aSeed.w * 37.)) - .5) * 1.7;
          float y = u < T1 ? v0 * u - 4.905 * u * u : 0.;
          float u2 = u - T1, v1 = v0 * .42, T2 = 2. * v1 / 9.81;
          if (u2 > 0.) y = u2 < T2 ? v1 * u2 - 4.905 * u2 * u2 : 0.;
          at = vec3(land.x + out_.x * min(u, T1 + T2), max(y, 0.) + .012, land.y + out_.y * min(u, T1 + T2));
        }
        float d = distance(at, cameraPosition);
        bool falling = length(streak) > 0.;
        // Falling stones smear thin; a stone passing the lens is a blur, not a grain.
        float size = max(mix(.004, .0095, aSeed.w) * (falling ? .62 : 1.) * min(1., .35 + d * .24), d * uPx * .8);
        vec4 a = viewMatrix * vec4(at, 1.), b = viewMatrix * vec4(at - streak, 1.);
        vec2 dir = normalize(a.xy - b.xy + vec2(1e-5, -1e-5));
        vec4 v = mix(b, a, position.y);
        v.xy += vec2(-dir.y, dir.x) * position.x * size + dir * (position.y * 2. - 1.) * size;
        vQ = vec2(position.x, position.y * 2. - 1.);
        vA = uAmount * (falling ? smoothstep(.8, 2.9, d) * .40 : smoothstep(.3, .9, d) * .95);
        gl_Position = projectionMatrix * v;
      }`, `${LIT} void main() {
        float l = length(vQ); float a = (1.0 - smoothstep(.55, 1., l));
        gl_FragColor = vec4(mix(uHaze, vec3(1.), .75) * uSkyPower * (1.1 + .5 * (1.0 - smoothstep(0., .6, length(vQ - vec2(-.3, .35))))), a * vA);${OUT}}`, [11, 7, 11]))
    for (const m of [rain, splash, snow, hail]) { m.frustumCulled = false; m.renderOrder = 5 }
    return { rain, splash, snow, hail }
  }, [share])

  const group = useRef<THREE.Group>(null)
  useFrame(({ size, viewport }, dt) => {
    const d = Math.min(dt, 0.05)
    const w = windUniforms.uWind.value
    const gust = w.x * 4.6 + w.z * 1.2
    const run = (m: THREE.Mesh, amount: number, fall: number, drift: number) => {
      m.visible = amount > 0.01
      const u = (m.material as THREE.ShaderMaterial).uniforms
      u.uAmount.value = amount
      const v = u.uVel.value as THREE.Vector3
      v.set(WIND_DIR.x * gust * drift, -fall, WIND_DIR.y * gust * drift)
      ;(u.uFall.value as THREE.Vector3).addScaledVector(v, d)
      u.uPx.value = 1 / (size.height * viewport.dpr) * 0.54
    }
    run(set.rain, live.rain, 8.6, 0.95)
    run(set.splash, live.rain, 0, 0)
    run(set.snow, live.snowfall, 0.95, 0.62)
    run(set.hail, live.hail, 11, 0.8)
  })
  useEffect(() => () => {
    for (const m of Object.values(set)) { m.geometry.dispose(); (m.material as THREE.Material).dispose() }
  }, [set])

  return (
    <group ref={group}>
      <primitive object={set.rain} />
      <primitive object={set.splash} />
      <primitive object={set.snow} />
      <primitive object={set.hail} />
    </group>
  )
}
