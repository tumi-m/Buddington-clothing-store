// FILE: src/data/garments.ts
// Every piece that can be taken out to the field: the six in the collection
// and the three in the Ghost capsule.

import { GHOST_PIECES, PRODUCTS } from './products'

export interface Garment {
  /** Stable id, kebab-case. Matches the product id or a ghost-0X tag. */
  id: string
  name: string
  /** Tech-pack style code, house grammar. */
  code: string
  /** Display price. */
  price: string
  /** Numeric unit price and currency, for the bag. */
  priceValue: number
  currency: string
  /** Digital sample, front. Used by the bag and as the still fallback. */
  image: string
  /** The same picture at rail size. */
  thumb: string
}

export const GARMENTS: Garment[] = [...PRODUCTS, ...GHOST_PIECES].map(p => ({
  id: p.id,
  name: p.name,
  code: p.code,
  price: `${p.currency}${p.price.toLocaleString('en-GB')}`,
  priceValue: p.price,
  currency: p.currency,
  image: p.renders.front,
  thumb: `/renders/${p.id}-thumb.webp`,
}))

export function getGarmentById(id: string): Garment | undefined {
  return GARMENTS.find(g => g.id === id)
}
