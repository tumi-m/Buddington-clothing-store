// FILE: src/world/sky.glsl.ts
// The sky as a function of direction, so the dome, the water and the light on
// the garment are all looking at the same evening.

export const SKY_UNIFORMS_GLSL = /* glsl */ `
  uniform vec3 uSunDir, uSun, uZenith, uHorizon, uHaze, uCloudLit, uCloudDark;
  uniform float uCloud, uStars, uSkyPower, uSunPower, uFog, uWet, uSnow;
`

export const SKY_GLSL = /* glsl */ `
  float hash21(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
  }
  float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(mix(hash21(i), hash21(i + vec2(1, 0)), f.x), mix(hash21(i + vec2(0, 1)), hash21(i + 1.0), f.x), f.y);
  }
  float fbm(vec2 p) {
    float a = 0.5, s = 0.0;
    mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
    for (int i = 0; i < CLOUD_OCTAVES; i++) { s += a * vnoise(p); p = m * p + 3.7; a *= 0.5; }
    return s;
  }
  // Broken cloud is billows inside masses: the large shape decides where it
  // is, folded noise gives it lumps, and only the edges are pulled by the wind.
  float cloudField(vec2 p, float drift) {
    vec2 q = p + vec2(-drift, drift * 0.25);
    float mass = vnoise(q * 0.55 + 2.3) * 0.62 + vnoise(q * 1.23 + 7.1) * 0.38;
    float a = 0.5, s = 0.0;
    vec2 r = q * 1.9 + 0.55 * (vec2(vnoise(q * 1.7 + 4.1), vnoise(q * 1.7 + 9.3)) - 0.5);
    mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
    for (int i = 0; i < CLOUD_OCTAVES; i++) { s += a * (1.0 - abs(2.0 * vnoise(r) - 1.0)); r = m * r + 3.7; a *= 0.52; }
    return mass * 0.62 + s * 0.40;
  }
  vec3 clearSky(vec3 d) {
    float h = max(d.y, 0.0);
    // Warm to blue by way of pale, not by way of grey: the air between them is
    // brighter than either.
    vec3 pale = (uHorizon * 0.42 + uZenith * 0.72) * vec3(0.94, 1.16, 1.12);
    vec3 c = mix(uHorizon, pale, smoothstep(0.0, 0.17, h));
    c = mix(c, uZenith, smoothstep(0.10, 0.66, h));
    float s = max(dot(d, uSunDir), 0.0);
    float veil = 1.0 - 0.82 * uCloud * uCloud;
    c += uSun * uSunPower * veil * (0.030 * pow(s, 4.0) + 0.075 * pow(s, 28.0) + 0.22 * pow(s, 320.0));
    return c;
  }
  vec3 skyAt(vec3 d, float drift) {
    vec3 c = clearSky(d);
    float cover = 0.0;
    if (uStars > 0.01 && d.y > 0.0) {
      vec2 g = vec2(atan(d.x, -d.z) * 58.0, d.y * 74.0);
      vec2 id = floor(g);
      float r = hash21(id);
      vec2 o = fract(g) - vec2(hash21(id + 7.1), hash21(id + 3.7)) * 0.6 - 0.2;
      float tw = 0.75 + 0.25 * sin(drift * 60.0 + r * 40.0);
      c += uStars * smoothstep(0.90, 1.0, r) * (1.0 - smoothstep(0.0, 0.075, length(o))) * tw * vec3(0.85, 0.92, 1.0) * (0.25 + 1.4 * fract(r * 57.0)) * smoothstep(0.02, 0.25, d.y);
    }
    if (d.y > 0.004) {
      vec2 p = d.xz / (d.y + 0.15) * 0.92;
      float n = cloudField(p, drift);
      float edge = mix(0.70, 0.16, uCloud);
      float a = smoothstep(edge, edge + mix(0.20, 0.32, uCloud), n);
      vec2 toward = normalize(uSunDir.xz) * 0.16;
      float thick = cloudField(p + toward, drift);
      float lit = clamp(0.60 + (n - thick) * 2.1 - (n - 0.5) * 1.5 * uCloud, 0.0, 1.0);
      float near = pow(max(dot(d, uSunDir), 0.0), 7.0);
      vec3 col = mix(uCloudDark, uCloudLit, lit);
      col += uSun * uSunPower * near * (1.0 - a * 0.75) * 0.16 * (1.0 - 0.8 * uCloud * uCloud);
      float fade = smoothstep(0.004, 0.13, d.y);
      cover = a * fade;
      c = mix(c, col, cover * 0.94);
    }
    // The disc shines through cloud or is lost in it, never in front of it, and
    // the lens spreads it: there is no hard edge on the sun.
    float s = max(dot(d, uSunDir), 0.0);
    float through = pow(1.0 - 0.96 * cover, 3.0);
    float veil = 1.0 - 0.82 * uCloud * uCloud;
    c += uSun * uSunPower * veil * (through * 5.0 * smoothstep(0.99990, 0.99999, s) + (0.25 + 0.75 * through) * (0.50 * pow(s, 5200.0) + 0.12 * pow(s, 700.0)));
    return c * uSkyPower;
  }
`

/** The far and near land strips from scripts/blender/land.py. */
export const LAND_GLSL = /* glsl */ `
  uniform sampler2D uFarA, uFarL, uNearA, uNearL;
  uniform float uLand;
  vec2 stripUv(vec3 d) {
    float az = degrees(atan(d.x, -d.z));
    float el = degrees(asin(clamp(d.y, -1.0, 1.0)));
    return vec2((az + 110.0) / 220.0, (el + 5.0) / 22.0);
  }
  /** The mountain, broader and lower than it was modelled: three kilometres of
   *  flat top to one of height, as it is from the Cape Flats. */
  vec2 farUv(vec3 d) {
    float az = degrees(atan(d.x, -d.z)) / 1.17;
    float el = degrees(asin(clamp(d.y, -1.0, 1.0))) / 0.88;
    return vec2((az + 110.0) / 220.0, (el + 5.0) / 22.0);
  }
  vec4 landStrip(sampler2D A, sampler2D L, vec2 uv, float haze, vec3 air) {
    if (uv.x <= 0.0 || uv.x >= 1.0 || uv.y >= 0.995) return vec4(0.0);
    uv.y = max(uv.y, 0.004);
    vec4 a = texture2D(A, uv);
    vec3 l = texture2D(L, uv).rgb;
    float overcast = 1.0 - 0.9 * uCloud * uCloud;
    vec3 amb = mix(uHorizon, uZenith, 0.55) * uSkyPower;
    // Quartzite and fynbos: grey rock, green slopes. Kilometres of sea air stand
    // between it and here, and they take the orange out of the sun.
    vec3 lamp = mix(uSun, vec3(dot(uSun, vec3(0.333))), 0.55);
    vec3 rock = mix(vec3(dot(a.rgb, vec3(0.3, 0.55, 0.15))), a.rgb, 1.35) * vec3(0.90, 1.0, 0.98);
    vec3 c = max(rock, 0.0) * (lamp * uSunPower * overcast * l.r * 0.56 + amb * l.g * 1.12);
    c = mix(c, vec3(0.86, 0.90, 0.95) * dot(amb, vec3(0.4)) * 2.2 * l.g, uSnow * 0.55 * smoothstep(0.15, 0.7, l.g));
    float f = 1.0 - exp(-l.b * haze);
    c = mix(c, air, clamp(f, 0.0, 1.0));
    float ends = smoothstep(0.0, 0.05, uv.x) * (1.0 - smoothstep(0.95, 1.0, uv.x));
    return vec4(c, a.a * ends);
  }
`
