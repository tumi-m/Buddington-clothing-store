// FILE: src/data/products.ts
// Product model and seed data for the storefront: the single source of truth
// for the editorial screens and the bag.
//
// A piece is only ever pictured by its own renders: digital samples made from
// the garment's 3D pattern. Transparent WebP, 1200x1500, at
// public/renders/<id>-<view>.webp (the detail is an opaque cloth close-up).
// The site captions them as digital samples once per page. The campaign
// photographs show other clothes, so they live on the home page and not here.

export type ProductCategory = 'outerwear' | 'tailoring' | 'knitwear' | 'trousers'

/** What the collection page is narrowed to. */
export type ShopFilter = 'ALL' | ProductCategory

export interface ProductRenders {
  front: string
  back: string
  side: string
  detail: string
}

/** Flat ground a piece is shown on. Dark cloth needs light, pale cloth needs ink. */
export type Ground = 'paper' | 'fog' | 'ink'

export interface SpecRow {
  label: string
  value: string
}

export interface Product {
  /** Stable id, kebab-case. */
  id: string
  /** Tech-pack style code, house grammar STYLE A41-X-000. */
  code: string
  name: string
  price: number
  currency: string
  category: ProductCategory
  /** Optional merchandising badge, e.g. "NEW", "LAST PIECE". */
  badge?: string
  colorway: string
  /** Short editorial line. */
  description: string
  renders: ProductRenders
  ground: Ground
  /**
   * How far the front sample may be enlarged before the garment meets the edge
   * of its frame. The samples share one true scale, so a jacket leaves more air
   * around it than a coat does.
   */
  zoom: number
  /** Only what is known about the piece. A missing row is a missing fact. */
  spec: SpecRow[]
}

export interface GhostPiece {
  id: string
  code: string
  name: string
  price: number
  currency: string
  renders: ProductRenders
  zoom: number
}

export const SIZES = ['XS', 'S', 'M', 'L', 'XL'] as const

function rendersFor(id: string): ProductRenders {
  return {
    front: `/renders/${id}-front.webp`,
    back: `/renders/${id}-back.webp`,
    side: `/renders/${id}-side.webp`,
    detail: `/renders/${id}-detail.webp`,
  }
}

const WOOL_CARE = 'Do not wash. Professional dry-clean only. Steam to refresh. Store on a broad hanger.'
const MODEL = 'Campaign model is 188 cm and wears M.'

export const PRODUCTS: Product[] = [
  {
    id: 'obsidian-coat',
    code: 'A41-S-002',
    name: 'Obsidian Coat',
    price: 890,
    currency: '£',
    category: 'outerwear',
    badge: 'NEW',
    colorway: 'Obsidian / Black',
    description: 'Weighted wool melton, blind-stitched hem. A coat that carries its own quiet mass.',
    renders: rendersFor('obsidian-coat'),
    ground: 'fog',
    zoom: 1.19,
    spec: [
      { label: 'Cloth', value: 'Virgin wool melton' },
      { label: 'Lining', value: 'Cupro' },
      { label: 'Finish', value: 'Hem blind-stitched in rayon thread' },
      { label: 'Fit', value: `Cut oversized, dropped shoulder. ${MODEL}` },
      { label: 'Care', value: WOOL_CARE },
    ],
  },
  {
    id: 'void-jacket',
    code: 'A41-S-014',
    name: 'Void Jacket',
    price: 650,
    currency: '£',
    category: 'outerwear',
    colorway: 'Soot / Char',
    description: 'Technical shell with taped seams and a dropped shoulder line.',
    renders: rendersFor('void-jacket'),
    ground: 'paper',
    zoom: 1.34,
    spec: [
      { label: 'Cloth', value: 'Technical shell' },
      { label: 'Finish', value: 'Taped seams' },
      { label: 'Fit', value: `Cut oversized, dropped shoulder. ${MODEL}` },
    ],
  },
  {
    id: 'dusk-trousers',
    code: 'A41-S-031',
    name: 'Dusk Trousers',
    price: 390,
    currency: '£',
    category: 'trousers',
    badge: 'LAST PIECE',
    colorway: 'Dusk / Olive-black',
    description: 'High-rise, tapered leg. Side-release closure at the waist.',
    renders: rendersFor('dusk-trousers'),
    ground: 'fog',
    zoom: 1.18,
    spec: [
      { label: 'Cut', value: 'High rise, tapered leg' },
      { label: 'Closure', value: 'Side-release at the waist' },
      { label: 'Fit', value: MODEL },
    ],
  },
  {
    id: 'ashford-blazer',
    code: 'A41-T-008',
    name: 'Ashford Blazer',
    price: 740,
    currency: '£',
    category: 'tailoring',
    colorway: 'Ash / Stone',
    description: 'Unstructured one-button silhouette in pressed mohair blend.',
    renders: rendersFor('ashford-blazer'),
    ground: 'ink',
    zoom: 1.59,
    spec: [
      { label: 'Cloth', value: 'Pressed mohair blend' },
      { label: 'Cut', value: 'Unstructured, one button' },
      { label: 'Fit', value: `Cut oversized. ${MODEL}` },
      { label: 'Care', value: WOOL_CARE },
    ],
  },
  {
    id: 'monolith-knit',
    code: 'A41-K-005',
    name: 'Monolith Knit',
    price: 410,
    currency: '£',
    category: 'knitwear',
    badge: 'NEW',
    colorway: 'Monolith / Carbon',
    description: 'Heavy-gauge merino with a rolled crew neck.',
    renders: rendersFor('monolith-knit'),
    ground: 'paper',
    zoom: 1.42,
    spec: [
      { label: 'Cloth', value: 'Heavy-gauge merino' },
      { label: 'Neck', value: 'Rolled crew' },
      { label: 'Fit', value: `Cut oversized. ${MODEL}` },
      { label: 'Care', value: WOOL_CARE },
    ],
  },
  {
    id: 'verge-overshirt',
    code: 'A41-S-022',
    name: 'Verge Overshirt',
    price: 480,
    currency: '£',
    category: 'outerwear',
    colorway: 'Verge / Slate',
    description: 'Boxy overshirt cut from waxed cotton, worn open or buttoned through.',
    renders: rendersFor('verge-overshirt'),
    ground: 'fog',
    zoom: 1.38,
    spec: [
      { label: 'Cloth', value: 'Waxed cotton' },
      { label: 'Cut', value: 'Boxy, worn open or buttoned through' },
      { label: 'Fit', value: MODEL },
    ],
  },
]

export const GHOST_PIECES: GhostPiece[] = [
  { id: 'ghost-01', code: 'GHOST-01', name: 'Spectre Shell', price: 720, currency: '£', renders: rendersFor('ghost-01'), zoom: 1.34 },
  { id: 'ghost-02', code: 'GHOST-02', name: 'Phantom Hood', price: 540, currency: '£', renders: rendersFor('ghost-02'), zoom: 1.15 },
  { id: 'ghost-03', code: 'GHOST-03', name: 'Wraith Trouser', price: 430, currency: '£', renders: rendersFor('ghost-03'), zoom: 1.18 },
]

export function getProductById(id: string): Product | undefined {
  return PRODUCTS.find(p => p.id === id)
}

/**
 * The sample picture for a bag line. Looked up by id rather than trusted from
 * the line, because stored bags outlive the image paths they were saved with.
 */
export function getSampleImage(id: string): string | undefined {
  return (getProductById(id) ?? GHOST_PIECES.find(g => g.id === id))?.renders.front
}

export function formatPrice(product: Pick<Product, 'price' | 'currency'>): string {
  return `${product.currency}${product.price.toLocaleString('en-GB')}`
}
