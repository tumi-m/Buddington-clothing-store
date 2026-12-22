// FILE: src/world/tone.ts
// The film stock. AgX rolls highlights off the way negative does; on its own it
// is flat, so this adds the grade that would follow: a little more contrast,
// a little more colour. Installed as three's custom operator before any
// material compiles.

import * as THREE from 'three'

const GRADE = /* glsl */ `
vec3 CustomToneMapping( vec3 color ) {
  const mat3 IN_ = mat3(
    vec3( 0.856627153315983, 0.137318972929847, 0.11189821299995 ),
    vec3( 0.0951212405381588, 0.761241990602591, 0.0767994186031903 ),
    vec3( 0.0482516061458583, 0.101439036467562, 0.811302368396859 ) );
  const mat3 OUT_ = mat3(
    vec3( 1.1271005818144368, - 0.1413297634984383, - 0.14132976349843826 ),
    vec3( - 0.11060664309660323, 1.157823702216272, - 0.11060664309660294 ),
    vec3( - 0.016493938717834573, - 0.016493938717834257, 1.2519364065950405 ) );
  color *= toneMappingExposure;
  color = LINEAR_SRGB_TO_LINEAR_REC2020 * color;
  color = IN_ * color;
  color = max( color, 1e-10 );
  color = clamp( ( log2( color ) + 12.47393 ) / 16.5, 0.0, 1.0 );
  color = agxDefaultContrastApprox( color );
  color = pow( max( color, 0.0 ), vec3( 1.2 ) );
  float l = dot( color, vec3( 0.2126, 0.7152, 0.0722 ) );
  color = l + 1.28 * ( color - l );
  color = OUT_ * color;
  color = pow( max( vec3( 0.0 ), color ), vec3( 2.2 ) );
  color = LINEAR_REC2020_TO_LINEAR_SRGB * color;
  return clamp( color, 0.0, 1.0 );
}`

const STUB = 'vec3 CustomToneMapping( vec3 color ) { return color; }'
const chunk = THREE.ShaderChunk.tonemapping_pars_fragment
// If a later three renames the stub, fall back to plain AgX, not to no tone curve.
const graded = chunk.includes(STUB)
if (graded) THREE.ShaderChunk.tonemapping_pars_fragment = chunk.replace(STUB, GRADE)

export const FIELD_TONE = graded ? THREE.CustomToneMapping : THREE.AgXToneMapping
