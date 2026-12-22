// FILE: src/world/garmentMaterial.ts
// Cloth on the GPU: follow the cage, then draw seams, hems, lining, damp and
// snow. The seam lines come from distances baked per vertex, so they stay sharp
// at any range without a texture.

import * as THREE from 'three'
import { persist } from './persist'
import { weave } from './fabric'
import type { Weave } from './fabric'
import { moodUniforms } from './mood'
import type { Sample } from './samples'

const FOLLOW = /* glsl */ `
  attribute vec4 aBone, aWeight, aData, aKind;
  uniform highp sampler2D uBones;
  varying vec4 vData; varying float vKind; varying vec3 vRest; varying float vUp; varying vec2 vCloth;
  /** 1 where cloth that lay under another layer no longer does. */
  varying float vBare;
  vec3 turn(vec4 q, vec3 v) { return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v); }
  void follow(inout vec3 p, inout vec3 n) {
    vec3 op = vec3(0.0), on = vec3(0.0);
    float bare = 0.0;
    for (int i = 0; i < 4; i++) {
      int b = int(aBone[i] + 0.5);
      vec4 q = texelFetch(uBones, ivec2(0, b), 0);
      vec4 t = texelFetch(uBones, ivec2(1, b), 0);
      bare += aWeight[i] * t.w;
      op += aWeight[i] * (turn(q, p) + t.xyz);
      on += aWeight[i] * turn(q, n);
    }
    p = op; n = normalize(on); vBare = bare;
  }
`

const CUT = /* glsl */ `
  uniform float uCut; uniform float uEdge;
  float cutNoise(vec3 p) {
    vec3 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
    #define H(o) fract(sin(dot(i + o, vec3(127.1, 311.7, 74.7))) * 43758.5453)
    return mix(mix(mix(H(vec3(0,0,0)), H(vec3(1,0,0)), f.x), mix(H(vec3(0,1,0)), H(vec3(1,1,0)), f.x), f.y),
               mix(mix(H(vec3(0,0,1)), H(vec3(1,0,1)), f.x), mix(H(vec3(0,1,1)), H(vec3(1,1,1)), f.x), f.y), f.z);
  }
  // A change of clothes travels downwind through the cloth.
  void cut(vec3 rest) {
    if (uCut <= 0.001) return;
    float at = 0.5 - rest.x * 0.95 + (cutNoise(rest * vec3(9.0, 5.0, 9.0)) - 0.5) * 0.42;
    float a = uCut * 1.9 - 0.45;
    if (uEdge > 0.0 ? at < a : at > a) discard;
  }
`

/** Raised fibre, and how much daylight gets through, by cloth. */
const FINISH: Record<Weave, [nap: number, thin: number]> = {
  melton: [1, 0], merino: [1, 0.12], mohair: [0.7, 0.2], fleece: [0.8, 0.05], twill: [0.35, 0.12], shell: [0.1, 0.55], waxed: [0.14, 0.12],
}

/** What a standard surface leaves out of cloth: fibres standing off the edge,
 *  lit from behind, and daylight coming through a thin weave. */
const NAP = /* glsl */ `
  #include <lights_physical_pars_fragment>
  uniform float uThin;
  void RE_Direct_Cloth(const in IncidentLight L, const in vec3 P, const in vec3 N, const in vec3 V, const in vec3 cN, const in PhysicalMaterial m, inout ReflectedLight r) {
    RE_Direct_Physical(L, P, N, V, cN, m, r);
    float nv = min(abs(dot(N, V)), 1.0);
    // An edge that turns inside one pixel is a glint, not a halo: let it go.
    float graze = pow(1.0 - nv, 2.2) * (1.0 - 0.9 * smoothstep(0.05, 0.28, fwidth(nv)));
    float behind = pow(clamp(dot(-V, L.direction) * 0.5 + 0.5, 0.0, 1.0), 2.0);
    float wrap = clamp((dot(N, L.direction) + 0.35) / 1.35, 0.0, 1.0);
    r.directDiffuse += L.color * (m.diffuseColor * 0.6 + 0.035) * graze * wrap * (0.35 + 1.5 * behind) * uNap;
    r.directDiffuse += L.color * m.diffuseColor * m.diffuseColor * 1.6 * clamp(-dot(N, L.direction), 0.0, 1.0) * uThin;
  }
  #undef RE_Direct
  #define RE_Direct RE_Direct_Cloth
`

function followVertex(s: { vertexShader: string }) {
  s.vertexShader = s.vertexShader
    .replace('#include <common>', `#include <common>\n${FOLLOW}`)
    .replace('#include <beginnormal_vertex>', 'vec3 fp = position; vec3 fn = normal; follow(fp, fn); vec3 objectNormal = fn;')
    .replace('#include <begin_vertex>', 'vec3 transformed = fp; vData = aData; vKind = aKind.x; vRest = position; vUp = fn.y; vCloth = uv;')
}

export interface GarmentMaterials {
  surface: THREE.MeshPhysicalMaterial
  shadow: THREE.MeshDepthMaterial
  cut: { value: number }
  /** 1 leaving, -1 arriving */
  edge: { value: number }
  dispose(): void
}

let dazzle: Promise<THREE.Texture> | null = null
/** The Ghost print. Waited for: without it the cloth is black. */
export function loadPrint(): Promise<THREE.Texture> {
  if (!dazzle) {
    dazzle = persist(() => new THREE.TextureLoader().loadAsync('/world/dazzle.webp')).then(t => {
      t.wrapS = t.wrapT = THREE.RepeatWrapping
      t.colorSpace = THREE.SRGBColorSpace
      t.anisotropy = 8
      return t
    })
    dazzle.catch(() => { dazzle = null })
  }
  return dazzle
}

/** The woven label inside the back neck. */
let label: THREE.CanvasTexture | null = null
function labelTexture(): THREE.CanvasTexture {
  if (!label) {
    const c = document.createElement('canvas')
    c.width = 512
    c.height = 164
    const g = c.getContext('2d')
    if (g) {
      g.fillStyle = '#efece4'
      g.fillRect(0, 0, 512, 164)
      g.fillStyle = '#0b0d12'
      g.font = '600 62px "Archivo Variable", Archivo, Arial, sans-serif'
      g.textAlign = 'center'
      g.fillText('Buddington', 256, 88)
      g.font = '400 26px "Archivo Variable", Archivo, Arial, sans-serif'
      g.fillText('A/W 41', 256, 130)
    }
    label = new THREE.CanvasTexture(c)
    label.colorSpace = THREE.SRGBColorSpace
    label.anisotropy = 8
  }
  return label
}

export function garmentMaterials(sample: Sample, bones: THREE.DataTexture, print: THREE.Texture | null): GarmentMaterials {
  const c = (hex: string) => new THREE.Color(hex)
  const tones = [sample.outer, sample.trim, sample.outer, sample.rib, sample.tape, sample.lining, sample.metal, '#ffffff'].map(c)
  const cut = { value: 0 }
  const edge = { value: 1 }
  const shared = { uBones: { value: bones }, uCut: cut, uEdge: edge }

  const relief = sample.weave === 'melton' ? 0.42 : sample.weave === 'merino' ? 1 : 0.7

  const surface = new THREE.MeshPhysicalMaterial({
    side: THREE.DoubleSide,
    roughness: sample.roughness,
    normalMap: weave(sample.weave),
    normalScale: new THREE.Vector2(relief, relief),
    // The nap term lights the edges; this only softens the turn of the cloth.
    sheen: sample.sheen * 0.45,
    sheenRoughness: 0.5,
    sheenColor: c(sample.outer).lerp(new THREE.Color('#ffffff'), 0.12),
  })
  surface.onBeforeCompile = s => {
    Object.assign(s.uniforms, shared, {
      uTone: { value: tones },
      uLining: { value: c(sample.lining) },
      uHeather: { value: sample.heather },
      uDazzle: { value: print },
      uLabel: { value: labelTexture() },
      uWet: moodUniforms.uWet,
      uSnow: moodUniforms.uSnow,
      uHaze: moodUniforms.uHaze,
      uSun: moodUniforms.uSun,
      uSkyPower: moodUniforms.uSkyPower,
      uSunPower: moodUniforms.uSunPower,
      uBead: { value: sample.weave === 'waxed' || sample.weave === 'shell' ? 1 : 0 },
      uNap: { value: FINISH[sample.weave][0] },
      uThin: { value: FINISH[sample.weave][1] },
    })
    followVertex(s)
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', `#include <common>
        ${CUT}
        varying vec4 vData; varying float vKind; varying vec3 vRest; varying float vUp, vBare; varying vec2 vCloth;
        uniform vec3 uTone[8]; uniform vec3 uLining, uHaze, uSun; uniform float uBead, uNap, uHeather, uWet, uSnow, uSkyPower, uSunPower;
        uniform sampler2D uDazzle, uLabel;
        // Thinner than a pixel, a stitch is a tone, not a dot. \`a\` is the size of
        // a pixel on the cloth: the distance to a seam folds back on itself at
        // the seam, so its own derivative vanishes exactly where it is needed.
        float lineAt(float d, float at, float w, float a) { return (1. - smoothstep(max(0., w - a), w + a, abs(d - at))) * min(1., 1.1 * w / a); }`)
      .replace('#include <lights_physical_pars_fragment>', NAP)
      .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\ncut(vRest);')
      .replace('#include <color_fragment>', `
        int kind = int(vKind + .5);
        // Seen edge on, a triangle is thinner than the grid it is drawn on and which
        // way it faces is a toss-up: taken at its word it puts a dashed line of
        // lining round every sleeve. The smooth normal has to agree.
        bool away = !gl_FrontFacing && dot(normalize(vNormal), normalize(vViewPosition)) < -.04;
        bool inside = away && kind == 0;
        float occ = inside ? vData.y : vData.x;
        occ = mix(occ, max(occ, .82), smoothstep(.15, .7, vBare));
        float seam = vData.z * .064, hem = vData.w * .064;
        float px = .75 * max(length(dFdx(vRest)), length(dFdy(vRest))) + 1e-5;
        vec3 tone = uTone[kind];
        float yarn = texture2D(normalMap, vNormalMapUv).a - .5;
        ${sample.dazzle ? 'if (kind != 4 && kind != 6 && kind != 7) tone *= texture2D(uDazzle, vCloth * .92).rgb;' : ''}
        if (inside) tone = uLining;
        if (kind == 7) tone = texture2D(uLabel, vCloth).rgb;
        tone *= 1. + yarn * uHeather * (inside || kind == 7 ? .2 : 1.7);
        // Wool is never one colour: the nap lies this way and that.
        float brushed = cutNoise(vRest * vec3(21., 13., 21.)) * .6 + cutNoise(vRest * vec3(74., 46., 74.)) * .4 - .5;
        if (!inside && kind != 7) tone *= 1. + brushed * .34 * uNap;
        // A seam is a valley with a pressed ridge either side of it.
        float valley = kind == 0 ? lineAt(seam, 0., .0011, px) : 0.;
        float ridge = kind == 0 ? (1. - smoothstep(.002, .0075, seam)) * (1. - valley) : 0.;
        float stitched = kind == 0 && !inside ? lineAt(hem, .021, .0006, px) : 0.;
        tone *= 1. - .62 * valley - .30 * stitched; tone *= 1. + .10 * ridge;
        float soak = uWet * (inside ? .15 : smoothstep(-.35, .55, vUp + .55 * cutNoise(vRest * 7.)));
        // Wet cloth darkens, but black has nowhere left to go.
        tone *= mix(1., mix(.74, .46, smoothstep(.02, .22, dot(tone, vec3(.30, .59, .11)))), soak);
        // Rain runs off waxed cloth and stands on it in beads.
        float bead = uWet * uBead * (inside ? 0. : smoothstep(.80, .88, cutNoise(vRest * vec3(290., 230., 290.))) * smoothstep(.42, .75, cutNoise(vRest * 23.) + .4 * vUp));
        tone *= 1. + .55 * bead;
        // Snow lies where the cloth is flat enough, and thins to single flakes
        // where it is not.
        float grain = .62 * cutNoise(vRest * 19.) + .38 * cutNoise(vRest * 61.);
        float flake = .5 * cutNoise(vRest * 170.) + .5 * cutNoise(vRest * 390.);
        float deep = inside ? 0. : uSnow * (vUp * .95 + .04 + .26 * grain) - .30;
        float lie = smoothstep(-.02, .34, deep - .30 * flake);
        // Thin at its edge, so the cloth shows through it, and blue in its own shade.
        tone = mix(tone, mix(vec3(.52, .60, .72), vec3(.84, .88, .93), smoothstep(.15, .75, lie)), lie * lie * (3. - 2. * lie) * .5 + lie * .5);
        diffuseColor.rgb = tone;`)
      .replace('#include <roughnessmap_fragment>', `
        float roughnessFactor = kind == 6 ? .32 : inside ? .52 : kind == 7 ? .8 : roughness;
        roughnessFactor = mix(roughnessFactor, max(.26, roughness - .5), soak * .85);
        roughnessFactor = mix(roughnessFactor, .08, bead);
        roughnessFactor = mix(roughnessFactor, .85, lie);`)
      .replace('#include <normal_fragment_begin>', THREE.ShaderChunk.normal_fragment_begin.replace('gl_FrontFacing ? 1.0 : - 1.0', 'away ? - 1.0 : 1.0'))
      // Lining is a flat satin, whatever the cloth outside it is.
      .replace('#include <normal_fragment_maps>', THREE.ShaderChunk.normal_fragment_maps.replace('mapN.xy *= normalScale;', 'mapN.xy *= normalScale * (inside ? .10 : 1.);'))
      .replace('#include <aomap_fragment>', `
        float open = mix(.10, 1., occ * occ);
        // The bounce card, held low at front right: whatever light there is,
        // returned to the side of the cloth the sun has left.
        vec3 card = normalize((viewMatrix * vec4(.50, .10, .86, 0.)).xyz);
        float facing = .5 + .5 * dot(normal, card);
        reflectedLight.indirectDiffuse += BRDF_Lambert(diffuseColor.rgb) * (uHaze * uSkyPower * 4. + uSun * uSunPower * .12) * facing * sqrt(max(facing, 0.));
        // Under rain cloud the crew hold a silk over it, high and to the left, or a
        // dark jacket is only a hole in the weather.
        vec3 silk = normalize((viewMatrix * vec4(-.52, .58, .63, 0.)).xyz);
        float lit = max(0., .25 + .75 * dot(normal, silk));
        reflectedLight.indirectDiffuse += BRDF_Lambert(diffuseColor.rgb) * uHaze * uSkyPower * uWet * 5.5 * lit * lit;
        reflectedLight.indirectDiffuse *= open * mix(.94, 1., smoothstep(.015, .16, dot(diffuseColor.rgb, vec3(.30, .59, .11))));
        reflectedLight.indirectSpecular *= open;
        reflectedLight.directDiffuse *= mix(1., open, .35);
        // Balanced for the cloth, not the evening: under a warm sun navy stays
        // navy, and black is exposed for as black.
        vec3 balance = mix(vec3(1.), dot(uSun, vec3(.30, .59, .11)) / max(uSun, vec3(.05)), .74 * step(uSun.b, uSun.r));
        balance *= mix(.66, 1., smoothstep(.015, .16, dot(diffuseColor.rgb, vec3(.30, .59, .11))));
        reflectedLight.directDiffuse *= balance;
        reflectedLight.directSpecular *= balance;
        #ifdef USE_SHEEN
          sheenSpecularDirect *= balance;
          sheenSpecularIndirect *= open;
        #endif`)
  }
  surface.customProgramCacheKey = () => `garment${sample.dazzle ? '-dazzle' : ''}`

  const shadow = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, side: THREE.DoubleSide })
  shadow.onBeforeCompile = s => {
    Object.assign(s.uniforms, shared)
    s.vertexShader = s.vertexShader
      .replace('#include <common>', `#include <common>\n${FOLLOW}`)
      .replace('#include <begin_vertex>', 'vec3 fp = position; vec3 fn = vec3(0., 1., 0.); follow(fp, fn); vec3 transformed = fp; vData = aData; vKind = 0.; vRest = position; vUp = 0.; vCloth = vec2(0.);')
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', `#include <common>\n${CUT}\nvarying vec3 vRest;`)
      .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\ncut(vRest);')
  }
  shadow.customProgramCacheKey = () => 'garment-shadow'

  return {
    surface, shadow, cut, edge,
    dispose() { surface.dispose(); shadow.dispose() },
  }
}
