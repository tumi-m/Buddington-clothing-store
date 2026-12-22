// FILE: src/components/Shop.tsx
// Collection. The garments are the picture: digital samples at full cell size on
// flat grounds, in an uneven grid ruled by single hairlines. The filters are the
// headline, set as five lines of plain type; the live one stands open. Hover or
// focus wipes a sample round to its back and opens its name.
// Signal red: at most once per screen, on the first "last piece" only.

import type { View } from '../types'
import { PRODUCTS, formatPrice, type Product, type ShopFilter } from '../data/products'
import { useCart } from '../cart/CartContext'
import { FolioBar } from './FolioBar'
import { FolioFooter } from './FolioFooter'
import { AssetPlate } from './AssetPlate'

const FILTERS: { key: ShopFilter; label: string }[] = [
  { key: 'ALL',        label: 'All' },
  { key: 'outerwear',  label: 'Outerwear' },
  { key: 'tailoring',  label: 'Tailoring' },
  { key: 'knitwear',   label: 'Knitwear' },
  { key: 'trousers',   label: 'Trousers' },
]

const inFilter = (f: ShopFilter) => (f === 'ALL' ? PRODUCTS : PRODUCTS.filter(p => p.category === f))

/**
 * Column spans of the 12-column desktop grid, after the lead cell. The lead
 * piece always takes 7 beside the 5-column headline, so one result fills the
 * screen as deliberately as six do.
 */
function spansFor(rest: number): number[] {
  const rows: number[][] = []
  let left = rest
  while (left > 0) {
    if (left === 1) { rows.push([12]); left = 0 }
    else if (left === 2 || left === 4) { rows.push(rows.length % 2 ? [5, 7] : [7, 5]); left -= 2 }
    else { rows.push([4, 3, 5]); left -= 3 }
  }
  return rows.flat()
}

// Literal class names, so Tailwind can see them.
const SPAN: Record<number, string> = {
  3: 'lg:col-span-3', 4: 'lg:col-span-4', 5: 'lg:col-span-5', 7: 'lg:col-span-7', 12: 'lg:col-span-12',
}

export interface ShopProps {
  /** Held by App, so going back from a piece finds the page as it was left. */
  filter: ShopFilter
  onFilter: (f: ShopFilter) => void
  onOpenProduct: (id: string) => void
  onNavigate: (v: View) => void
  onViewInElements: (garmentId: string) => void
}

export function Shop({ filter, onFilter, onOpenProduct, onNavigate, onViewInElements }: ShopProps) {
  const shown = inFilter(filter)
  const spans = [7, ...spansFor(shown.length - 1)]
  const firstLast = shown.find(p => p.badge === 'LAST PIECE')?.id

  return (
    <>
      <section
        aria-label="The collection"
        className="safe-x grid grid-cols-2 gap-px bg-ink lg:grid-cols-12"
      >
        {/* Headline cell: the filters are the largest type on the page. */}
        <div className="col-span-2 flex flex-col justify-between gutter bg-paper pb-6 pt-7 lg:col-span-5 lg:min-h-[calc(100svh-4rem)] lg:pb-9 lg:pt-9">
          <h1 className="text-[1.05rem] font-bold leading-snug tracking-[-0.01em] sm:text-[1.25rem]">
            Autumn / Winter 2041
          </h1>

          <div role="group" aria-label="Show" className="mt-6 flex flex-col items-start lg:mt-0">
            {FILTERS.map(f => {
              const active = filter === f.key
              return (
                <button
                  key={f.key}
                  onClick={() => onFilter(f.key)}
                  aria-pressed={active}
                  className={`filter-word gauge relative flex items-start font-extrabold uppercase leading-[0.96] tracking-[-0.03em] ${
                    active ? 'gauge-on text-ink' : 'text-mute hover:text-ink'
                  }`}
                >
                  {f.label}
                  <span aria-hidden="true" className="ml-[0.4em] mt-[0.42em] text-[0.24em] font-semibold tracking-normal [font-stretch:100%]">
                    {inFilter(f.key).length}
                  </span>
                </button>
              )
            })}
          </div>

          <div className="mt-7 max-w-[27rem] lg:mt-0">
            <p className="text-balance text-[1rem] leading-relaxed text-mute">
              Cut for weight and drape. Open a piece for its cloth and sizes, or take it straight
              out into the weather.
            </p>
            {/* Announced to screen readers when the filter changes. */}
            <p role="status" className="sr-only">
              {shown.length} {shown.length === 1 ? 'piece' : 'pieces'}
            </p>
          </div>
        </div>

        {shown.map((p, i) => (
          <Piece
            key={`${filter}-${p.id}`}
            product={p}
            span={SPAN[spans[i]] ?? ''}
            lead={i === 0}
            half={i % 3 !== 0 && !(i % 3 === 1 && i === shown.length - 1)}
            badgeTone={p.id === firstLast ? 'signal' : p.badge ? 'neutral' : 'none'}
            onOpen={() => onOpenProduct(p.id)}
            onViewInElements={() => onViewInElements(p.id)}
          />
        ))}

        {shown.length === 0 && (
          <div className="col-span-2 flex flex-col items-start justify-end gap-6 bg-fog p-6 lg:col-span-7 lg:p-10">
            <p className="film-display text-[2.4rem] uppercase">Nothing hangs here yet.</p>
            <button onClick={() => onFilter('ALL')} className="btn-secondary">Show all pieces</button>
          </div>
        )}
      </section>

      <FolioBar section="Collection" />

      <section className="gauge-host gutter flex min-h-[62svh] lg:min-h-[70svh] flex-col justify-between bg-accent-deep pb-6 pt-14 text-white lg:pb-10 lg:pt-20">
        <h2 className="max-w-[12ch] font-extrabold uppercase leading-[0.88] tracking-[-0.035em] [font-stretch:112%] [word-spacing:0.1em]" style={{ fontSize: 'clamp(2.6rem, 12.6vw, 10rem)' }}>
          Not sure how it hangs?
        </h2>
        <div className="mt-10 flex flex-col items-start gap-6 lg:flex-row lg:items-end lg:justify-between">
          <p className="max-w-[30rem] text-balance text-[1.05rem] leading-relaxed text-white">
            Put any piece out in live wind, rain, snow or hail.
          </p>
          <button
            onClick={() => onNavigate('experience')}
            className="min-h-[3.5rem] bg-paper px-8 text-[1.05rem] font-bold text-ink transition-colors duration-150 hover:bg-ink hover:text-paper"
          >
            Open the experience
          </button>
        </div>
      </section>

      <FolioFooter tone="ink" />
    </>
  )
}

const GROUND = { paper: 'bg-paper text-ink', fog: 'bg-fog text-ink', ink: 'bg-ink text-paper' } as const

interface PieceProps {
  product: Product
  span: string
  lead: boolean
  /** Half the width of a phone, rather than all of it. */
  half: boolean
  badgeTone: 'signal' | 'neutral' | 'none'
  onOpen: () => void
  onViewInElements: () => void
}

function Piece({ product, span, lead, half, badgeTone, onOpen, onViewInElements }: PieceProps) {
  const { addItem } = useCart()
  const ink = product.ground === 'ink'
  const quiet = ink ? 'text-paper/75' : 'text-mute'
  const rule = ink ? 'border-white/25' : 'border-ink/20'

  const quickAdd = () =>
    addItem({
      id: product.id, code: product.code, name: product.name,
      price: product.price, currency: product.currency, image: product.renders.front,
    })

  return (
    <article
      className={`piece cell-in relative flex flex-col ${GROUND[product.ground]} ${half ? 'col-span-1' : 'col-span-2'} ${span}`}
    >
      {/* Only the lead cell stretches its picture. The others keep it to one height,
          so that names and prices in a row start on one line, and what a piece has
          to say beyond them goes below. */}
      <div className={`piece-field relative overflow-hidden ${lead ? 'piece-field-lead flex-1' : ''}`}>
        <AssetPlate
          src={product.renders.front}
          label={`${product.code} / FRONT`}
          alt={`${product.name} in ${product.colorway}, front`}
          eager={lead}
          className="!absolute inset-0"
          imgStyle={{ scale: String(product.zoom) }}
        />
        <AssetPlate
          src={product.renders.back}
          label={`${product.code} / BACK`}
          tone={product.ground}
          className="wipe !absolute inset-0"
          imgStyle={{ scale: String(product.zoom) }}
        />
      </div>

      {/* The name's hit area covers the whole cell (::after); the two controls
          are its siblings and sit above it, so nothing nests. */}
      <div className={`piece-cap ${lead ? '' : 'flex-1'}`}>
        <h2 className="min-w-0">
          <button type="button" onClick={onOpen} className="piece-open text-left">
            <span className="gauge piece-name block font-extrabold uppercase leading-[0.95] tracking-[-0.025em]">
              {product.name}
            </span>
          </button>
        </h2>
        <p className="piece-price font-semibold tabular-nums">{formatPrice(product)}</p>
        <p className={`piece-colour ${quiet}`}>
          <span className="mr-3">{product.colorway}</span>
          {badgeTone !== 'none' && (
            <span className={`piece-badge mr-1 inline-block whitespace-nowrap font-semibold ${badgeTone === 'signal' ? 'text-signal' : ink ? 'text-accent-light' : 'text-accent-deep'}`}>
              {product.badge === 'LAST PIECE' ? 'Last piece' : 'New'}
            </span>
          )}
        </p>
      </div>
      {/* Side by side where the cell has room for both, one over the other where it
          has not, so that every cell says the same two things in full. */}
      <div className={`piece-acts relative z-10 border-t ${rule}`}>
        <button
          type="button"
          onClick={quickAdd}
          aria-label={`Add to bag: ${product.name}`}
          className={`piece-act ring-in transition-colors duration-150 hover:bg-accent-deep hover:text-white ${rule}`}
        >
          Add to bag <span aria-hidden="true">+</span>
        </button>
        <button
          type="button"
          onClick={onViewInElements}
          aria-label={`Try it in the weather: ${product.name}`}
          className={`piece-act ring-in transition-colors duration-150 ${rule} ${ink ? 'hover:bg-paper hover:text-ink' : 'hover:bg-ink hover:text-paper'}`}
        >
          Try it in the weather <span aria-hidden="true">→</span>
        </button>
      </div>
    </article>
  )
}
