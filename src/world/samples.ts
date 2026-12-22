// FILE: src/world/samples.ts
// How each piece is made up in the field: which pattern, which cloth, what the
// cloth weighs. Colours follow the colourways in src/data/products.ts and are
// the same numbers the still pictures are rendered with.

import type { ClothSpec } from './clothSim'
import type { Weave } from './fabric'

export interface Sample {
  /** Pattern file under public/garments/. Ghost pieces share a house pattern. */
  file: string
  weave: Weave
  cloth: ClothSpec
  outer: string
  lining: string
  trim: string
  rib: string
  tape: string
  metal: string
  roughness: number
  sheen: number
  /** Yarn-to-yarn colour variation, 0..1 */
  heather: number
  /** The capsule's disruptive print. */
  dazzle?: boolean
}

const SAMPLES: Record<string, Sample> = {
  'obsidian-coat': {
    file: 'obsidian-coat', weave: 'melton', cloth: { weight: 0.62, body: 0.75 },
    outer: '#292a30', lining: '#6a6058', trim: '#292a30', rib: '#292a30', tape: '#292a30', metal: '#0f0f10',
    roughness: 0.92, sheen: 0.9, heather: 0.34,
  },
  'void-jacket': {
    file: 'void-jacket', weave: 'shell', cloth: { weight: 0.24, body: 0.42, cord: 1 },
    outer: '#33363b', lining: '#777a7c', trim: '#2a2c30', rib: '#222428', tape: '#5a5f66', metal: '#15161a',
    roughness: 0.46, sheen: 0.1, heather: 0.08,
  },
  'dusk-trousers': {
    file: 'dusk-trousers', weave: 'twill', cloth: { weight: 0.34, body: 0.5 },
    outer: '#43443a', lining: '#8d8880', trim: '#43443a', rib: '#43443a', tape: '#43443a', metal: '#121215',
    roughness: 0.84, sheen: 0.25, heather: 0.2,
  },
  'ashford-blazer': {
    file: 'ashford-blazer', weave: 'mohair', cloth: { weight: 0.3, body: 0.55 },
    outer: '#a29b8e', lining: '#5f5a55', trim: '#a29b8e', rib: '#a29b8e', tape: '#a29b8e', metal: '#3a332c',
    roughness: 0.8, sheen: 0.45, heather: 0.5,
  },
  'monolith-knit': {
    file: 'monolith-knit', weave: 'merino', cloth: { weight: 0.52, body: 0.35 },
    outer: '#34363a', lining: '#2b2d30', trim: '#34363a', rib: '#303236', tape: '#34363a', metal: '#111111',
    roughness: 0.95, sheen: 0.6, heather: 0.55,
  },
  'verge-overshirt': {
    file: 'verge-overshirt', weave: 'waxed', cloth: { weight: 0.38, body: 0.62 },
    outer: '#5a666e', lining: '#8b8a80', trim: '#5a666e', rib: '#5a666e', tape: '#5a666e', metal: '#1d2226',
    roughness: 0.58, sheen: 0.12, heather: 0.22,
  },
  'ghost-01': {
    file: 'void-jacket', weave: 'shell', cloth: { weight: 0.22, body: 0.4, cord: 1 },
    outer: '#ffffff', lining: '#2a2b2e', trim: '#ffffff', rib: '#ffffff', tape: '#101114', metal: '#0c0c0e',
    roughness: 0.55, sheen: 0.05, heather: 0.06, dazzle: true,
  },
  'ghost-02': {
    file: 'phantom-hood', weave: 'fleece', cloth: { weight: 0.42, body: 0.4, cord: 0.5 },
    outer: '#ffffff', lining: '#1d1e21', trim: '#ffffff', rib: '#ffffff', tape: '#101114', metal: '#0c0c0e',
    roughness: 0.9, sheen: 0.3, heather: 0.2, dazzle: true,
  },
  'ghost-03': {
    file: 'dusk-trousers', weave: 'twill', cloth: { weight: 0.3, body: 0.45 },
    outer: '#ffffff', lining: '#232427', trim: '#ffffff', rib: '#ffffff', tape: '#101114', metal: '#0c0c0e',
    roughness: 0.8, sheen: 0.15, heather: 0.12, dazzle: true,
  },
}

export function sampleFor(id: string): Sample {
  return SAMPLES[id] ?? SAMPLES['obsidian-coat']
}
