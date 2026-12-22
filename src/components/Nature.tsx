// FILE: src/components/Nature.tsx
// The place: a vlei under Table Mountain. Pasture, reeds, water, and the
// animals that belong there. Nothing here is posed for the camera; the garment
// is standing in somewhere that was already going on without it.

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useFrame, useLoader } from '@react-three/fiber'
import * as THREE from 'three'
import type { ReactNode } from 'react'
import { Fauna, HERD } from './Fauna'
import { Guard } from './Guard'
import { skyDrift } from './SkyDome'
import { KEY_DIR, moodUniforms } from '../world/mood'
import { persist } from '../world/persist'
import { LAND_GLSL, SKY_GLSL, SKY_UNIFORMS_GLSL } from '../world/sky.glsl'
import { groundAt, seeded, shoreZ, TERRAIN_GLSL, WATER } from '../world/terrain'
import { useLand } from '../world/useLand'
import { onMachineLine, WIND_GLSL, windUniforms } from '../world/wind'

interface NatureProps {
  quality: 'high' | 'low'
}

type Cell = { name: string; kind: string; uv: [number, number, number, number]; width: number; height: number }

/** Light through a leaf, added to the standard material's direct light. */
const LEAF_LIGHT = /* glsl */ `
  #include <lights_physical_pars_fragment>
  uniform float uWet, uSnow;
  void RE_Direct_Leaf(const in IncidentLight L, const in vec3 P, const in vec3 N, const in vec3 V, const in vec3 cN, const in PhysicalMaterial m, inout ReflectedLight r) {
    RE_Direct_Physical(L, P, N, V, cN, m, r);
    float through = pow(clamp(dot(-V, L.direction) * 0.5 + 0.5, 0.0, 1.0), 5.0);
    float wrap = clamp(0.5 - 0.5 * dot(N, L.direction), 0.0, 1.0);
    r.directDiffuse += L.color * m.diffuseColor * vec3(1.05, 1.12, 0.55) * (through * 0.42 + wrap * 0.10) * vThrough;
  }
  #undef RE_Direct
  #define RE_Direct RE_Direct_Leaf
`

/** Sky light the garment and the machine keep off the ground beneath them. It
 *  is what puts a hanging thing in a place instead of in front of it. */
const COVER = /* glsl */ `
  uniform float uCloud;
  float coverAt(vec2 p) {
    vec2 q = p - vec2(.18, -.04); vec2 a = vec2(q.x - q.y * .2, q.y + q.x * .2) / vec2(.74, .40), b = (p - uBlow.xy) / vec2(.66, .56);
    // Under cloud there is no shadow to deepen, only a wide faint one.
    // What stands on the ground darkens it close to, whatever the sky does.
    vec2 c = (p - uBlow.xy) / .30;
    return (.80 * exp(-dot(a, a)) + .62 * exp(-dot(b, b))) * (1. - .58 * uCloud * uCloud) + .26 * uCloud * uCloud * exp(-dot(c, c));
  }
  uniform float uSunPower;
  /** Nobody is in the clothes, but somebody casts the shadow: feet, legs, back,
   *  head. The garment throws its own, and this joins it to the ground. At a
   *  height above the ground, \`up\`, the same shadow is met earlier. */
  float wearerAt(vec2 p, float up) {
    vec2 fall = vec2(${(-KEY_DIR.x / KEY_DIR.y).toFixed(4)}, ${(-KEY_DIR.z / KEY_DIR.y).toFixed(4)});
    p += fall * up;
    float l = length(fall), h = dot(p, fall) / (l * l), s = abs(dot(p, vec2(-fall.y, fall.x)) / l);
    float w = mix(.125, .060, smoothstep(.02, .11, h));
    w = mix(w, .092, smoothstep(.12, .80, h));
    w = mix(w, .130, smoothstep(.80, 1.10, h));
    w = mix(w, .052, smoothstep(1.40, 1.51, h));
    float up1 = (h - 1.645) / .125, skull = 1. - up1 * up1;
    w = max(w * step(h, 1.60), .098 * sqrt(max(skull, 0.)));
    float soft = .007 + .017 * max(h, 0.);
    return (1. - smoothstep(w - soft, w + soft, s)) * smoothstep(-.10, -.05, h) * step(.001, w) * smoothstep(3., 9., uSunPower);
  }`

export function Nature({ quality }: NatureProps) {
  return (
    <group>
      <Water />
      <NearBank />
      <Growing>
        <Ground />
        <Grass count={quality === 'high' ? 13500 : 5200} span={quality === 'high' ? 11.5 : 9.5} />
        <Grass count={quality === 'high' ? 21000 : 7500} span={44} coarse />
        <Flora quality={quality} />
      </Growing>
      <Fauna />
    </group>
  )
}

const GROUND = ['/world/ground-albedo.webp', '/world/ground-normal.webp']
const BLADE = '/world/grass-blade.webp'
const FLORA = ['/world/flora-albedo.webp', '/world/flora-normal.webp']

/** A picture of the ground that fails to arrive costs the ground, not the
 *  garment, and only until it can be fetched. The loader remembers failures
 *  for the life of the page, so it has to be told to forget. */
function Growing({ children }: { children: ReactNode }) {
  const [attempt, setAttempt] = useState(0)
  const timer = useRef(0)
  const onBreak = useCallback(() => {
    for (const files of [GROUND, BLADE, FLORA]) useLoader.clear(THREE.TextureLoader, files)
    timer.current = window.setTimeout(() => setAttempt(a => a + 1), Math.min(30_000, 1500 * 2 ** attempt))
  }, [attempt])
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return (
    <Guard key={attempt} fallback={null} onBreak={onBreak}>
      <Suspense fallback={null}>{children}</Suspense>
    </Guard>
  )
}

// ── Ground ──────────────────────────────────────────────────────────────────

function Ground() {
  const [map, normalMap] = useLoader(THREE.TextureLoader, GROUND)
  const { geometry, material } = useMemo(() => {
    for (const t of [map, normalMap]) {
      t.wrapS = t.wrapT = THREE.RepeatWrapping
      t.anisotropy = 8
    }
    map.colorSpace = THREE.SRGBColorSpace
    // Finer underfoot, coarser toward the haze.
    const g = new THREE.PlaneGeometry(2, 2, 230, 230)
    const p = g.attributes.position as THREE.BufferAttribute
    const uv = g.attributes.uv as THREE.BufferAttribute
    for (let i = 0; i < p.count; i++) {
      const spread = (v: number) => Math.sign(v) * Math.pow(Math.abs(v), 2.1) * 150
      const x = spread(p.getX(i))
      const z = -spread(p.getY(i))
      p.setXYZ(i, x, groundAt(x, z), z)
      uv.setXY(i, x / 2.4, -z / 2.4)
    }
    g.computeVertexNormals()
    const m = new THREE.MeshStandardMaterial({ map, normalMap, roughness: 0.95, normalScale: new THREE.Vector2(0.9, 0.9) })
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, windUniforms, { uWet: moodUniforms.uWet, uSnow: moodUniforms.uSnow, uCloud: moodUniforms.uCloud, uSunPower: moodUniforms.uSunPower })
      s.vertexShader = s.vertexShader
        .replace('#include <common>', '#include <common>\nvarying vec3 vAt;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvAt = position;')
      s.fragmentShader = s.fragmentShader
        .replace('#include <common>', `#include <common>
          varying vec3 vAt;
          uniform float uWet, uSnow, uTime; uniform vec4 uBlow;
          float h2(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
          float n2(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f); return mix(mix(h2(i), h2(i+vec2(1,0)), f.x), mix(h2(i+vec2(0,1)), h2(i+1.), f.x), f.y); }
          ${COVER}`)
        .replace('#include <aomap_fragment>', `float cover = coverAt(vAt.xz);
          // The sky is not all it reflects: low down there are reeds in the way.
          vec3 back = reflect(normalize(vAt - cameraPosition), normalize((vec4(normal, 0.) * viewMatrix).xyz));
          // The angle starts and ends behind the camera, or the join is a line in the water.
          float reeds = .12 + .15 * n2(vec2(atan(back.x, -back.z) * 5., 3.)) + .05 * n2(vec2(atan(back.x, -back.z) * 17., 7.));
          reflectedLight.indirectSpecular *= mix(1., mix(.20, .60, smoothstep(reeds - .11, reeds + .13, back.y)), smoothstep(0., .5, pool)); reflectedLight.indirectDiffuse *= 1. - cover; reflectedLight.directDiffuse *= (1. - .82 * cover) * (1. - .96 * wearerAt(vAt.xz, 0.));`)
        .replace('#include <map_fragment>', `
          // A second, larger, turned copy hides the tile.
          vec2 turned = mat2(.83, .56, -.56, .83) * vMapUv * 0.37 + 0.31;
          float patch_ = n2(vAt.xz * .23) * .6 + n2(vAt.xz * .9 + 5.) * .4;
          vec3 g = mix(texture2D(map, vMapUv).rgb, texture2D(map, turned).rgb, smoothstep(.35, .65, patch_));
          g = mix(g, g * vec3(1.30, 1.12, .72), smoothstep(.45, .8, n2(vAt.xz * .11 + 9.)) * .55);
          float mud = (1.0 - smoothstep(-.28, .10, vAt.y));
          g = mix(g, vec3(.085, .066, .046) * (.7 + .6 * n2(vAt.xz * 5.)), mud * .92);
          float damp_ = max(uWet, mud);
          g *= mix(1., .58, damp_);
          // Water stands where the ground is lowest and shows the sky back.
          float pool = smoothstep(.12, .85, uWet) * smoothstep(.50, .57, n2(vAt.xz * vec2(.62, 1.25) + 2.) * .78 + .22 * n2(vAt.xz * 3.1)) * (1. - mud);
          g *= mix(1., .42, pool);
          float lie = smoothstep(.30, .62, uSnow * 1.15 - .36 * n2(vAt.xz * 2.7) + .12 * n2(vAt.xz * 11.)) * (1. - mud);
          g = mix(g, vec3(.80, .84, .90), lie);
          diffuseColor.rgb *= g;`)
        .replace('#include <normal_fragment_maps>', `
          #include <normal_fragment_maps>
          // A film of water fills the grain of wet earth.
          normal = normalize(mix(normal, nonPerturbedNormal, .72 * uWet));
          if (pool > .01) {
            vec2 rip = vec2(0.);
            for (int k = 0; k < 2; k++) {
              vec2 q = vAt.xz * (3.1 + float(k) * 1.9) + float(k) * 3.7, id = floor(q);
              float r = h2(id), tt = fract(uTime * (1.1 + r * .6) + r * 9.);
              vec2 c = q - id - .5 - (vec2(h2(id + 5.), h2(id + 9.)) - .5) * .5;
              float l = length(c), w = l - tt * .42;
              rip += normalize(c + 1e-4) * sin(w * 40.) * exp(-w * w * 300.) * (1. - tt) * .20;
            }
            // Finer than a pixel a ring is only glitter, so it is let go before that.
            float close = 1. - smoothstep(.006, .022, length(fwidth(vAt.xz)));
            normal = normalize(mix(normal, normalize((viewMatrix * vec4(rip.x * close, 1., rip.y * close, 0.)).xyz), smoothstep(0., .35, pool)));
          }`)
        .replace('#include <roughnessmap_fragment>', `
          float roughnessFactor = mix(.96, .30, damp_ * smoothstep(.35, .75, n2(vAt.xz * 1.6 + 2.)));
          roughnessFactor = mix(roughnessFactor, .06, pool);
          roughnessFactor = mix(roughnessFactor, .8, lie);`)
    }
    return { geometry: g, material: m }
  }, [map, normalMap])
  return <mesh geometry={geometry} material={material} receiveShadow />
}

// ── Grass ───────────────────────────────────────────────────────────────────

/** Blades wrap round the garment, so a field costs the same as a patch. */
function Grass({ count, span, coarse = false }: { count: number; span: number; coarse?: boolean }) {
  const blade = useLoader(THREE.TextureLoader, BLADE)
  const { geometry, material } = useMemo(() => {
    blade.colorSpace = THREE.SRGBColorSpace
    blade.anisotropy = 4
    // One instance is a tuft of blades that share a root and little else.
    const SEG = coarse ? 2 : 3
    const TUFT = coarse ? 5 : 7
    const pos: number[] = []
    const idx: number[] = []
    for (let k = 0; k < TUFT; k++) {
      const o = pos.length / 3
      for (let i = 0; i <= SEG; i++) {
        const t = i / SEG
        pos.push(-1, t, k, 1, t, k)
        if (i < SEG) idx.push(o + i * 2, o + i * 2 + 1, o + i * 2 + 3, o + i * 2, o + i * 2 + 3, o + i * 2 + 2)
      }
    }
    const g = new THREE.InstancedBufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
    g.setAttribute('normal', new THREE.Float32BufferAttribute(new Float32Array(pos.length), 3))
    g.setIndex(idx)
    const rnd = seeded(coarse ? 11 : 5)
    const at = new Float32Array(count * 4)
    for (let i = 0; i < count; i++) {
      at[i * 4] = (rnd() - 0.5) * span
      at[i * 4 + 1] = (rnd() - 0.5) * span
      at[i * 4 + 2] = rnd()
      at[i * 4 + 3] = rnd()
    }
    g.setAttribute('aAt', new THREE.InstancedBufferAttribute(at, 4))
    g.instanceCount = count

    const m = new THREE.MeshStandardMaterial({ map: blade, side: THREE.DoubleSide, roughness: 0.62, alphaTest: 0.35 })
    m.defines = { ...m.defines, USE_UV: '' }
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, windUniforms, { uWet: moodUniforms.uWet, uSnow: moodUniforms.uSnow, uCloud: moodUniforms.uCloud, uSunPower: moodUniforms.uSunPower })
      s.vertexShader = s.vertexShader
        .replace('#include <common>', `#include <common>
          attribute vec4 aAt;
          varying float vThrough; varying float vT; varying vec3 vTint; varying float vCover; varying float vWearer;
          uniform float uSnow;
          ${WIND_GLSL}
          ${COVER}
          ${TERRAIN_GLSL}
          float hh(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
          float nn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f); return mix(mix(hh(i), hh(i+vec2(1,0)), f.x), mix(hh(i+vec2(0,1)), hh(i+1.), f.x), f.y); }`)
        .replace('#include <uv_vertex>', `
          vec2 base = aAt.xy;
          float t = position.y, leaf = position.z;
          float r1 = fract(aAt.z + leaf * .6180), r2 = fract(aAt.w + leaf * .7548);
          float r3 = fract(r1 * 57.31), r4 = fract(r2 * 91.7);
          float cl = nn(base * 1.1 + 3.), big = nn(base * .27 + 8.);
          vec2 fan = vec2(cos(leaf * 2.4 + aAt.z * 6.28), sin(leaf * 2.4 + aAt.z * 6.28));
          base += fan * ${coarse ? '.13' : '.045'} * (.25 + r3);
          float y0 = groundAt(base);
          float cl2 = nn(base * 3.1 + 11.);
          float ht = mix(.07, .40, cl * cl * (.45 + .9 * cl2)) * (.50 + .85 * r1) + .16 * big * step(.86, r2);
          ${coarse ? 'ht *= 1.18;' : ''}
          // Trodden where the wearer stands: two feet and nothing else.
          float feet = min(length((base - vec2(.105, .05)) * vec2(1.15, .72)), length((base - vec2(-.105, .02)) * vec2(1.15, .72)));
          float tread = smoothstep(.075, .19, feet);
          float ring = smoothstep(.25, 1.3, length(base));
          ht *= mix(.38, 1., ring) * mix(.16, 1., tread);
          // And between them and the machine, where the crew has been to and fro
          // all day: worn short, so the shadow has something to lie on.
          float worn = length((base - vec2(.98, -.46)) / vec2(1.55, .95)) + .28 * (nn(base * 2.6 + 21.) - .5);
          ht *= mix(.26, 1., smoothstep(.55, 1.12, worn));
          ht *= mix(1., .42, exp(-pow(length((base - uBlow.xy) / .75), 4.)));
          float edge = max(abs(base.x), abs(base.y)) / ${(span / 2).toFixed(1)};
          ht *= ${coarse ? '(1.0 - smoothstep(.8, 1., edge)) * smoothstep(5.4, 7.2, length(base))' : '(1.0 - smoothstep(.72, 1., edge))'};
          ht *= smoothstep(-.31, -.13, y0) * (1. - .55 * uSnow);
          float wind = windAt(base);
          float flick = sin(uTime * (5. + 4. * r3) + r4 * 6.28 + base.x * 3.) * .10 * wind;
          float lean = .22 + .55 * r4;
          float yaw = r2 * 6.2831;
          vec2 face = vec2(cos(yaw), sin(yaw));
          vec2 own = mix(vec2(-face.y, face.x), fan, .6) * lean;
          // Snow weighs a blade down.
          vec2 bend = own * (1. + 1.6 * uSnow) + WIND_DIR * (wind * (1.0 + .5 * r1) + flick);
          bend += (vec2(r1, r3) - .5) * (1. - tread) * 3.2;
          float b = length(bend);
          vec2 bd = bend / max(b, 1e-4);
          float th = min(b, 1.45) * t;
          vec3 spine = vec3(bd.x * ht * t * sin(th * .72), ht * t * cos(th * .72), bd.y * ht * t * sin(th * .72));
          float w = ${coarse ? '.0100' : '.0031'} * (.75 + .6 * r3);
          vec3 bladePos = vec3(base.x, y0 - .012, base.y) + spine + vec3(face.x, 0., face.y) * position.x * w;
          vec3 along = normalize(vec3(bd.x * sin(th), cos(th), bd.y * sin(th)));
          vec3 bladeN = normalize(cross(vec3(face.x, 0., face.y), along));
          vT = t;
          vCover = coverAt(base);
          vWearer = wearerAt(bladePos.xz, bladePos.y);
          vThrough = smoothstep(.05, .7, t);
          float dry = smoothstep(.62, .98, big * .72 + r2 * .42);
          vTint = mix(mix(vec3(.34, .60, .24), vec3(.62, .86, .34), cl2), vec3(1.10, .93, .56), dry) * mix(.62, 1.10, cl);
          float row = floor(r3 * 2. + dry * 1.99);
          vMapUv = vec2(.02 + t * .96, (row + .5 + position.x * .46) / 4.);`)
        .replace('#include <beginnormal_vertex>', 'vec3 objectNormal = normalize(mix(bladeN * sign(dot(bladeN, cameraPosition - bladePos)), vec3(0., 1., 0.), .55));')
        .replace('#include <begin_vertex>', 'vec3 transformed = bladePos;')
      s.fragmentShader = s.fragmentShader
        .replace('#include <common>', '#include <common>\nvarying float vThrough; varying float vT; varying vec3 vTint; varying float vCover; varying float vWearer;')
        .replace('#include <lights_physical_pars_fragment>', LEAF_LIGHT)
        .replace('#include <map_fragment>', `
          #include <map_fragment>
          diffuseColor.rgb *= vTint * mix(.10 + .5 * uSnow, 1.10, smoothstep(0., .85, vT)) * mix(1., .72, uWet);
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(dot(diffuseColor.rgb, vec3(.34))) * vec3(1.06, 1., .84), uSnow * .55);
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.80, .85, .92), uSnow * mix(.52, .9, smoothstep(.05, .60, vT)));`)
        .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = mix(roughness, .28, uWet);')
        // Both faces of a blade are lit by the same soft normal.
        .replace('#include <normal_fragment_begin>', 'float faceDirection = 1.0; vec3 normal = normalize(vNormal); vec3 nonPerturbedNormal = normal;')
        .replace('#include <aomap_fragment>', 'reflectedLight.indirectDiffuse *= mix(.35 + .4 * uSnow, 1., vT) * (1. - vCover);\nreflectedLight.directDiffuse *= (1. - .82 * vCover) * (1. - .96 * vWearer);\nreflectedLight.indirectSpecular *= vT * .6 * (1. - vCover);')
    }
    // Two sowings, two programs: three compares the source of the function
    // above, which reads the same for both.
    m.customProgramCacheKey = () => `grass-${coarse}-${span}`
    return { geometry: g, material: m }
  }, [blade, count, span, coarse])
  useEffect(() => () => { geometry.dispose(); material.dispose() }, [geometry, material])
  return <mesh geometry={geometry} material={material} frustumCulled={false} receiveShadow />
}

// ── Reeds, fynbos, tussocks ─────────────────────────────────────────────────

function useAtlas(): Cell[] | null {
  const [cells, setCells] = useState<Cell[] | null>(null)
  useEffect(() => {
    let live = true
    persist(() => fetch('/world/flora.json').then(r => r.json() as Promise<Cell[]>)).then(c => { if (live) setCells(c) }).catch(() => undefined)
    return () => { live = false }
  }, [])
  return cells
}

function plant(cells: Cell[], quality: 'high' | 'low') {
  const rnd = seeded(41)
  const of = (...kinds: string[]) => cells.filter(c => kinds.includes(c.kind))
  const rows: { x: number; y: number; z: number; s: number; c: Cell; flip: number }[] = []
  const put = (set: Cell[], x: number, z: number, s: number) => {
    // Every animal stands clear, from its feet to the lens.
    if (HERD.some(([hx, hz]) => z > hz - 0.7 && z < hz + 7 && Math.abs(x - hx - ((z - hz) / (3.4 - hz)) * (0.36 - hx)) < 1.45)) return
    const c = set[Math.floor(rnd() * set.length)]
    rows.push({ x, y: groundAt(x, z) - 0.07, z, s, c, flip: rnd() < 0.5 ? -1 : 1 })
  }
  const share = quality === 'high' ? 1 : 0.55
  // Reeds stand in the shallows in masses, and leave the water open behind the
  // garment so there is somewhere for the eye to go.
  const mass = (x: number) =>
    Math.max(0, Math.sin(x * 0.43 + 0.9) * 0.6 + Math.sin(x * 1.13) * 0.35 + 0.35) * (1 - Math.exp(-((x + 0.6) ** 2) / 11))
  for (let i = 0; i < 1500 * share; i++) {
    const x = -44 + rnd() * 78
    if (rnd() > mass(x)) continue
    put(of('reed', 'reed', 'bulrush'), x, shoreZ(x) - 0.2 - rnd() * rnd() * 3.4, 0.78 + rnd() * 0.42)
  }
  for (let i = 0; i < 360 * share; i++) {
    const x = -30 + rnd() * 56
    put(of('restio', 'tussock', 'cover'), x, shoreZ(x) + 0.3 + rnd() * rnd() * 5, 0.7 + rnd() * 0.6)
  }
  for (let i = 0; i < 520 * share; i++) {
    const a = rnd() * 6.283
    const d = 3.4 + Math.pow(rnd(), 0.65) * 30
    const x = Math.cos(a) * d
    const z = Math.sin(a) * d
    if (z < shoreZ(x) + 0.6 || onMachineLine(x, z) < 1.3) continue
    // Nothing tall between the lens and the cloth.
    if (z > 0 && Math.abs(x - 0.1) < 0.75 + z * 0.12) continue
    const shrub = rnd() < 0.16 && d > 7
    put(shrub ? of('shrub') : of('tussock', 'restio'), x, z, (shrub ? 0.8 : 0.42) + rnd() * 0.5)
  }
  return rows
}

function Flora({ quality }: NatureProps) {
  const [map, normalMap] = useLoader(THREE.TextureLoader, FLORA)
  const cells = useAtlas()
  const built = useMemo(() => {
    if (!cells) return null
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = 8
    const rows = plant(cells, quality)
    const SEG = 5
    const pos: number[] = []
    const idx: number[] = []
    for (let i = 0; i <= SEG; i++) {
      pos.push(-0.5, i / SEG, 0, 0.5, i / SEG, 0)
      if (i < SEG) idx.push(i * 2, i * 2 + 1, i * 2 + 3, i * 2, i * 2 + 3, i * 2 + 2)
    }
    const g = new THREE.InstancedBufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
    g.setAttribute('normal', new THREE.Float32BufferAttribute(new Float32Array(pos.length), 3))
    g.setIndex(idx)
    const at = new Float32Array(rows.length * 4)
    const cell = new Float32Array(rows.length * 4)
    const size = new Float32Array(rows.length * 3)
    rows.forEach((r, i) => {
      at.set([r.x, r.y, r.z, (i * 0.618) % 1], i * 4)
      cell.set(r.c.uv, i * 4)
      size.set([r.c.width * r.s, r.c.height * r.s, r.flip], i * 3)
    })
    g.setAttribute('aAt', new THREE.InstancedBufferAttribute(at, 4))
    g.setAttribute('aCell', new THREE.InstancedBufferAttribute(cell, 4))
    g.setAttribute('aSize', new THREE.InstancedBufferAttribute(size, 3))
    g.instanceCount = rows.length

    const m = new THREE.MeshStandardMaterial({ map, side: THREE.DoubleSide, roughness: 0.75, alphaTest: 0.5, alphaToCoverage: true })
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, windUniforms, { uNor: { value: normalMap }, uWet: moodUniforms.uWet, uSnow: moodUniforms.uSnow })
      s.vertexShader = s.vertexShader
        .replace('#include <common>', `#include <common>
          attribute vec4 aAt, aCell; attribute vec3 aSize;
          varying float vThrough; varying float vT; varying vec3 vSide; varying float vRnd; varying vec2 vLeaf;
          ${WIND_GLSL}`)
        .replace('#include <uv_vertex>', `
          vec3 to = cameraPosition - aAt.xyz; to.y = 0.; to = normalize(to);
          float turn = (aAt.w - .5) * .7;
          to.xz = mat2(cos(turn), -sin(turn), sin(turn), cos(turn)) * to.xz;
          vec3 side = vec3(to.z, 0., -to.x);
          vSide = side * aSize.z; vRnd = aAt.w; vLeaf = vec2(position.x * aSize.x, position.y * aSize.y);
          float t = position.y;
          float wind = windAt(aAt.xz);
          float sway = wind * .30 + sin(uTime * (1.5 + aAt.w) + aAt.w * 40. + t * 1.4) * .045 * (.3 + wind);
          vec3 put_ = aAt.xyz + side * position.x * aSize.x + vec3(0., t * aSize.y, 0.);
          float th = sway * t * t * aSize.y;
          put_.xz += WIND_DIR * th; put_.y -= th * th * .35;
          vT = t; vThrough = 1.;
          vMapUv = vec2(mix(aCell.x, aCell.z, position.x * aSize.z + .5), mix(aCell.y, aCell.w, t));`)
        .replace('#include <beginnormal_vertex>', 'vec3 objectNormal = to;')
        .replace('#include <begin_vertex>', 'vec3 transformed = put_;')
      s.fragmentShader = s.fragmentShader
        .replace('#include <common>', '#include <common>\nvarying float vThrough; varying float vT; varying vec3 vSide; varying float vRnd; varying vec2 vLeaf; uniform sampler2D uNor;\nfloat h2(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }\nfloat n2(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f); return mix(mix(h2(i), h2(i+vec2(1,0)), f.x), mix(h2(i+vec2(0,1)), h2(i+1.), f.x), f.y); }')
        .replace('#include <lights_physical_pars_fragment>', LEAF_LIGHT.replace('* vThrough;', '* texture2D(uNor, vMapUv).b * 1.5;'))
        .replace('#include <map_fragment>', `
          #include <map_fragment>
          // Distant leaves keep their weight instead of thinning to nothing.
          vec2 px = fwidth(vMapUv) * 2048.;
          diffuseColor.a *= 1. + clamp(log2(max(px.x, px.y)), 0., 4.) * .28;
          // No plant is sawn off level: it goes into the ground stem by stem.
          float stem = n2(vec2(vLeaf.x * 46., 3.) + vRnd * 57.) * .65 + n2(vec2(vLeaf.x * 11., 9.) + vRnd * 31.) * .35;
          diffuseColor.a *= smoothstep(-.012, .012, vLeaf.y - mix(.04 + .19 * stem * stem, .03 + .15 * n2(vec2(vLeaf.x * 5., 1.) + vRnd * 19.) + .05 * stem, uSnow));
          diffuseColor.rgb *= mix(.30 + .45 * uSnow, 1.08, smoothstep(.02, .42, vLeaf.y)) * mix(.62, .92, vRnd) * mix(1., .80, uWet);
          // Snow lies in clumps on whatever will hold it.
          float held = smoothstep(.47, .80, .62 * (1. - smoothstep(.04, .32, vLeaf.y)) + n2(vLeaf * vec2(15., 24.) + vRnd * 23.) * .55 + n2(vLeaf * vec2(52., 83.) + 7.) * .45 + .12 * vT);
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.78, .83, .90), uSnow * held * .85);`)
        .replace('#include <normal_fragment_begin>', `
          vec2 nt = texture2D(uNor, vMapUv).rg * 2. - 1.;
          vec3 fw = cross(vec3(0., 1., 0.), normalize(vSide));
          if (dot(fw, cameraPosition) < -1e4) fw = -fw;
          vec3 wn = normalize(normalize(vSide) * nt.x + vec3(0., 1., 0.) * (nt.y * .8 + .35) + normalize(vNormal * mat3(viewMatrix)) * sqrt(max(0., 1. - dot(nt, nt))));
          vec3 normal = normalize((viewMatrix * vec4(wn, 0.)).xyz); vec3 nonPerturbedNormal = normal; float faceDirection = 1.0;`)
        .replace('#include <aomap_fragment>', 'reflectedLight.indirectDiffuse *= mix(.45, 1., smoothstep(0., .5, vT));\nreflectedLight.indirectSpecular *= .35;')
    }
    return { g, m }
  }, [cells, map, normalMap, quality])
  useEffect(() => () => { built?.g.dispose(); built?.m.dispose() }, [built])
  if (!built) return null
  return <mesh geometry={built.g} material={built.m} frustumCulled={false} receiveShadow />
}

// ── Water ───────────────────────────────────────────────────────────────────

function Water() {
  const land = useLand()
  const material = useMemo(() => new THREE.ShaderMaterial({
    transparent: true,
    defines: { CLOUD_OCTAVES: 3 },
    uniforms: { ...moodUniforms, ...windUniforms, ...land, uDrift: skyDrift, uRain: { value: 0 } },
    vertexShader: /* glsl */ `
      varying vec3 vAt;
      void main() { vAt = (modelMatrix * vec4(position, 1.0)).xyz; gl_Position = projectionMatrix * viewMatrix * vec4(vAt, 1.0); }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vAt;
      uniform float uDrift, uRain;
      ${SKY_UNIFORMS_GLSL}
      ${SKY_GLSL}
      ${LAND_GLSL}
      ${WIND_GLSL}
      ${TERRAIN_GLSL}
      vec2 slope(vec2 p, float e) {
        float a = vnoise(p), b = vnoise(p + vec2(e, 0.)), c = vnoise(p + vec2(0., e));
        return vec2(a - b, a - c) / e;
      }
      void main() {
        vec3 v = vAt - cameraPosition;
        float dist = length(v);
        v /= dist;
        float wind = windAt(vAt.xz);
        vec2 dir = WIND_DIR;
        vec2 p = vAt.xz;
        // Three sizes of ripple; the small ones die with distance, as they do.
        float n1 = exp(-dist * .030), n2 = exp(-dist * .010);
        vec2 s = slope(p * vec2(1.1, 2.3) - dir * uTime * .55, .22) * .055 * n2;
        s += slope(p * vec2(3.4, 6.1) - dir * uTime * 1.1 + 7., .2) * .050 * n1;
        s += slope(p * 11. - dir * uTime * 1.7 + 3., .25) * .030 * n1 * n1;
        s *= .28 + 1.35 * wind;
        if (uRain > .01) {
          for (int k = 0; k < 2; k++) {
            vec2 q = p * (2.6 + float(k) * 1.7) + float(k) * 4.7;
            vec2 id = floor(q);
            float r = hash21(id), t = fract(uTime * (.9 + r * .5) + r * 9.);
            vec2 c = q - id - .5 - (vec2(hash21(id + 5.), hash21(id + 9.)) - .5) * .5;
            float l = length(c), w = l - t * .42;
            s += normalize(c + 1e-4) * sin(w * 46.) * exp(-w * w * 340.) * (1. - t) * .20 * uRain * n1;
          }
        }
        vec3 n = normalize(vec3(s.x, 1., s.y));
        vec3 r = reflect(v, n);
        r.y = abs(r.y);
        // Long reflections smear downward: sample a little lower than a mirror would.
        r = normalize(r + vec3(0., .012 * wind, 0.));
        vec3 sky = skyAt(r, uDrift);
        if (uLand > .5) {
          vec2 uv = farUv(r);
          vec3 air = mix(uHaze, clearSky(normalize(vec3(r.x, .03, r.z))), .55) * uSkyPower;
          vec4 far = landStrip(uFarA, uFarL, uv, .55 + uFog * 62., air);
          sky = mix(sky, far.rgb, far.a);
          // The bank is eighty metres off, not at infinity, so the water shows it
          // from lower down: reeds first, then trees, as a mirror would.
          for (int k = 0; k < 3; k++) {
            vec4 near = landStrip(uNearA, uNearL, stripUv(normalize(vec3(r.x, r.y - .0375 + float(k) * .006, r.z))), .4 + uFog * 9., uHaze * uSkyPower);
            sky = mix(sky, near.rgb, near.a * (k == 0 ? .8 : .4));
          }
        }
        float f = .022 + .978 * pow(1. - max(dot(-v, n), 0.), 5.);
        // Rough water never gives back the whole sky.
        f *= 1. - .30 * uCloud * uCloud;
        f *= mix(1., .82, wind * n1);
        vec3 deep = vec3(.030, .036, .026) * (uZenith * uSkyPower * 1.6 + uSun * uSunPower * .09 * (1. - .85 * uCloud * uCloud));
        vec3 c = mix(deep, sky, clamp(f, 0., 1.));
        float glint = pow(max(dot(reflect(v, normalize(vec3(s.x * 1.8, 1., s.y * 1.8))), uSunDir), 0.), 420.);
        c += uSun * uSunPower * glint * 1.6 * (1. - .95 * uCloud * uCloud);
        float depth = WATER - groundAt(p);
        c = mix(c * vec3(.62, .56, .46), c, smoothstep(0., .30, depth));
        c = mix(c, uHaze * uSkyPower * mix(1., .80, uCloud), 1. - exp(-pow(dist * uFog * .62, 1.6)));
        gl_FragColor = vec4(c, smoothstep(-.005, .055, depth));
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
  }), [land])
  useFrame(() => {
    material.uniforms.uRain.value = Math.min(1, moodUniforms.uWet.value * 1.1)
  })
  return (
    <mesh material={material} position={[-12, WATER, -46]} rotation-x={-Math.PI / 2} renderOrder={1}>
      <planeGeometry args={[170, 86]} />
    </mesh>
  )
}

// ── The far bank ────────────────────────────────────────────────────────────

/** Trees and reeds across the water, on a cylinder so they slide against the
 *  mountain as the camera moves. */
function NearBank() {
  const land = useLand()
  const { geometry, material } = useMemo(() => {
    const R = 92
    const A = THREE.MathUtils.degToRad(110)
    const N = 96
    const y0 = 1.2 + R * Math.tan(THREE.MathUtils.degToRad(-5))
    const y1 = 1.2 + R * Math.tan(THREE.MathUtils.degToRad(17))
    const pos: number[] = []
    const idx: number[] = []
    for (let i = 0; i <= N; i++) {
      const a = -A + (2 * A * i) / N
      pos.push(Math.sin(a) * R, y0, -Math.cos(a) * R, Math.sin(a) * R, y1, -Math.cos(a) * R)
      if (i < N) idx.push(i * 2, i * 2 + 2, i * 2 + 1, i * 2 + 1, i * 2 + 2, i * 2 + 3)
    }
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
    g.setIndex(idx)
    const m = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
      defines: { CLOUD_OCTAVES: 2 },
      uniforms: { ...moodUniforms, ...land },
      vertexShader: /* glsl */ `
        varying vec3 vAt;
        void main() { vAt = position; gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.0); }
      `,
      fragmentShader: /* glsl */ `
        varying vec3 vAt;
        ${SKY_UNIFORMS_GLSL}
        ${SKY_GLSL}
        ${LAND_GLSL}
        void main() {
          if (uLand < .5) discard;
          vec4 c = landStrip(uNearA, uNearL, stripUv(normalize(vAt - vec3(0., 1.2, 0.))), .25 + uFog * 26., uHaze * uSkyPower);
          if (c.a < .01) discard;
          gl_FragColor = c;
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }
      `,
    })
    return { geometry: g, material: m }
  }, [land])
  return <mesh geometry={geometry} material={material} renderOrder={-5} frustumCulled={false} />
}
