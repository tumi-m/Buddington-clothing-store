// FILE: src/components/SkyDome.tsx
// The sky, and everything too far away to walk to. It also lights the scene:
// the same function is baked into an environment map whenever the mood moves,
// so nothing on the garment reflects a studio that is not there.

import { useEffect, useMemo, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { LAND_GLSL, SKY_GLSL, SKY_UNIFORMS_GLSL } from '../world/sky.glsl'
import { live, moodUniforms } from '../world/mood'
import { useLand } from '../world/useLand'

export const skyDrift = { value: 0 }

const VERTEX = /* glsl */ `
  varying vec3 vDir;
  void main() {
    vDir = position;
    vec4 p = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0);
    gl_Position = p.xyww;
  }
`

const FRAGMENT = /* glsl */ `
  varying vec3 vDir;
  uniform float uDrift;
  ${SKY_UNIFORMS_GLSL}
  ${SKY_GLSL}
  ${LAND_GLSL}
  void main() {
    vec3 d = normalize(vDir);
    vec3 c = skyAt(d, uDrift);
    #ifdef WITH_LAND
      if (uLand > 0.5) {
        vec2 uv = farUv(d);
        vec3 air = mix(uHaze, clearSky(normalize(vec3(d.x, 0.03, d.z))) * vec3(0.84, 0.97, 1.13), 0.62) * uSkyPower;
        vec4 m = landStrip(uFarA, uFarL, uv, 0.55 + uFog * mix(62.0, 40.0, max(uWet, uSnow)), air);
        // In rain and snow the cloud base comes down over the top of it, ragged, and
        // what is left below keeps its cliffs.
        float low = max(uWet, uSnow);
        if (low > 0.01) {
          vec2 q = vec2(uv.x * 46.0 - uDrift * 7.0, uv.y * 15.0);
          float rag = fbm(q) * 0.65 + fbm(q * 2.6 + uDrift * 5.0) * 0.35;
          m.a *= 1.0 - low * 0.97 * smoothstep(0.395, 0.52, uv.y + (rag - 0.5) * 0.17);
        }
        // The tablecloth: south-easter cloud pouring over the flat summit.
        float cloth = smoothstep(0.50, 0.64, uCloud) * (1.0 - smoothstep(0.80, 1.0, uCloud));
        if (cloth > 0.01) {
          float above = 0.0;
          for (int i = 1; i <= 4; i++) above += texture2D(uFarA, uv - vec2(0.0, float(i) * 0.011)).a;
          vec2 q = vec2(uv.x * 210.0 - uDrift * 26.0, uv.y * 62.0);
          float n = fbm(q) * 0.6 + fbm(q * 2.7 + uDrift * 14.0) * 0.4;
          float high = smoothstep(0.40, 0.47, uv.y);
          float band = above * 0.25 * high * (1.0 - smoothstep(0.50, 0.60, uv.y));
          m = vec4(m.rgb, m.a);
          float w = smoothstep(0.30, 0.66, n * 0.75 + band * 0.55 - 0.12) * band * cloth;
          c = mix(c, m.rgb, m.a);
          c = mix(c, uCloudLit * uSkyPower * (0.86 + 0.25 * n), clamp(w * 1.25, 0.0, 0.96));
        } else {
          c = mix(c, m.rgb, m.a);
        }
      }
      if (d.y < 0.0) c = mix(c, uHaze * uSkyPower, (1.0 - smoothstep(-0.03, 0.0, d.y)));
    #else
      // Below the horizon the garment sees pasture, not sky.
      vec3 floor_ = mix(vec3(0.075, 0.095, 0.045), vec3(0.55, 0.58, 0.62), uSnow) * (uSun * uSunPower * 0.16 * (1.0 - 0.85 * uCloud * uCloud) + uZenith * uSkyPower * 1.4);
      c = mix(min(c, vec3(6.0)), floor_, (1.0 - smoothstep(-0.06, 0.02, d.y)));
    #endif
    gl_FragColor = vec4(c, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`

export function SkyDome({ detail = 5 }: { detail?: number }) {
  const { gl, scene } = useThree()
  const land = useLand()

  const material = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: VERTEX,
    fragmentShader: FRAGMENT,
    defines: { WITH_LAND: 1, CLOUD_OCTAVES: detail },
    uniforms: { ...moodUniforms, ...land, uDrift: skyDrift },
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
  }), [land, detail])

  const bake = useMemo(() => {
    const m = new THREE.ShaderMaterial({
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
      defines: { CLOUD_OCTAVES: 3 },
      uniforms: { ...moodUniforms, ...land, uDrift: skyDrift },
      side: THREE.BackSide,
      depthWrite: false,
      toneMapped: false,
    })
    const s = new THREE.Scene()
    s.add(new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), m))
    return { s, m }
  }, [land])

  const pmrem = useMemo(() => new THREE.PMREMGenerator(gl), [gl])
  const target = useRef<THREE.WebGLRenderTarget | null>(null)
  const last = useRef({ at: -10, key: '' })

  useFrame(({ clock }, dt) => {
    skyDrift.value += Math.min(dt, 0.05) * (0.004 + live.wind * 0.012)
    // Re-light only when the light has visibly changed.
    const key = [live.sunPower, live.skyPower, live.cloud, live.snow, live.zenith.r, live.horizon.g, live.zenith.b]
      .map(v => v.toFixed(2)).join()
    if (key === last.current.key || clock.elapsedTime - last.current.at < 0.22) return
    last.current = { at: clock.elapsedTime, key }
    const next = pmrem.fromScene(bake.s, 0.015, 0.1, 50)
    scene.environment = next.texture
    target.current?.dispose()
    target.current = next
  })

  useEffect(() => () => {
    scene.environment = null
    target.current?.dispose()
    pmrem.dispose()
    bake.m.dispose()
  }, [scene, pmrem, bake])

  return (
    <mesh material={material} renderOrder={-10} frustumCulled={false}>
      <sphereGeometry args={[10, 48, 24]} />
    </mesh>
  )
}
