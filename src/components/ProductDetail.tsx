// FILE: src/components/ProductDetail.tsx
// One piece. The left half is the gallery, edge to edge, and it scrolls; the
// right half is the buying column, and it stays put. Below them the known facts
// as a ruled table, then the pieces either side of this one.
//
// The name is set as a solid block, one word to a line. Every line has the one
// width a headline has on this site, and meets both edges of the column by size.
// On a short screen it is also what gives way, so the size and the way into the
// bag are always on screen beside the picture.
//
// App gives each piece a page of its own (`key`) and puts focus at the start of
// it, so there is nothing here about moving from one piece to the next.

import { useLayoutEffect, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent } from 'react'
import { PRODUCTS, SIZES, formatPrice } from '../data/products'
import type { Product } from '../data/products'
import { useCart } from '../cart/CartContext'
import { FolioBar } from './FolioBar'
import { FolioFooter } from './FolioFooter'
import { AssetPlate } from './AssetPlate'

export interface ProductDetailProps {
  product: Product
  onBack: () => void
  onViewInElements: (garmentId: string) => void
  /** Opens a neighbouring piece. */
  onOpenProduct: (id: string) => void
}

export function ProductDetail({ product, onBack, onViewInElements, onOpenProduct }: ProductDetailProps) {
  return (
    <>
      <Buy product={product} onBack={onBack} onViewInElements={onViewInElements} />
      <Spec product={product} />
      <Neighbours product={product} onOpen={onOpenProduct} />
      <FolioBar section={product.name} tone="ink" />
      <FolioFooter tone="ink" />
    </>
  )
}

// ── Gallery and buying column ───────────────────────────────────────────────

interface BuyProps {
  product: Product
  onBack: () => void
  onViewInElements: (garmentId: string) => void
}

function Buy({ product, onBack, onViewInElements }: BuyProps) {
  const { addItem } = useCart()
  const [size, setSize] = useState<string | null>(null)
  const [error, setError] = useState(false)
  const sizesRef = useRef<HTMLDivElement>(null)
  const fit = product.spec.find(s => s.label === 'Fit')?.value

  const addToBag = () => {
    if (!size) {
      // Don't silently add an unsized garment: say what is missing and go there.
      setError(true)
      sizesRef.current?.querySelector<HTMLButtonElement>('[role=radio]')?.focus()
      return
    }
    addItem({
      id: product.id, code: product.code, name: product.name,
      price: product.price, currency: product.currency, image: product.renders.front,
      size,
    })
  }

  const chooseSize = (s: string) => {
    setSize(s)
    setError(false)
  }

  // Arrow keys move the choice, as they do in any radio group.
  const onSizeKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
    if (!step) return
    e.preventDefault()
    const radios = [...(sizesRef.current?.querySelectorAll<HTMLButtonElement>('[role=radio]') ?? [])]
    const at = radios.indexOf(document.activeElement as HTMLButtonElement)
    const next = (Math.max(at, 0) + step + radios.length) % radios.length
    radios[next].focus()
    chooseSize(SIZES[next])
  }

  return (
    <section aria-label={product.name} className="border-b border-ink lg:grid lg:grid-cols-2 lg:gap-px lg:bg-ink">
      {/* Phones swipe through it, with the next picture showing at the edge. */}
      <div className="no-scrollbar flex snap-x snap-mandatory gap-px overflow-x-auto bg-ink lg:grid lg:grid-cols-2 lg:content-start lg:overflow-visible">
        <AssetPlate
          src={product.renders.front}
          alt={`${product.name} in ${product.colorway}, front`}
          label={`${product.code} / FRONT`}
          tone={product.ground}
          eager
          className="gallery-plate lg:col-span-2 lg:!aspect-auto lg:h-[calc(100svh-4rem)] lg:min-h-[34rem]"
          imgStyle={{ scale: String(product.zoom) }}
        />
        <AssetPlate
          src={product.renders.detail}
          alt={`${product.name}, the cloth close up`}
          label={`${product.code} / CLOTH`}
          tone={product.ground}
          fit="cover"
          className="gallery-plate lg:col-span-2 lg:!aspect-[1/1]"
        />
        <AssetPlate
          src={product.renders.side}
          alt={`${product.name}, side`}
          label={`${product.code} / SIDE`}
          tone={product.ground}
          className="gallery-plate"
          imgStyle={{ scale: String(product.zoom) }}
        />
        <AssetPlate
          src={product.renders.back}
          alt={`${product.name}, back`}
          label={`${product.code} / BACK`}
          tone={product.ground}
          className="gallery-plate"
          imgStyle={{ scale: String(product.zoom) }}
        />
      </div>

      {/* `contents` on phones: the action then sticks to the bottom of the
          screen for the whole section, not just for this column. Beside the
          gallery the column is exactly as tall as the screen under the bar. If a
          screen is too short even for that, it scrolls until its foot is in view
          and then stays: hung from the bottom, no part of it can get stuck. */}
      <div className="contents lg:flex lg:flex-col lg:justify-end lg:bg-paper">
        <div className="buy contents lg:sticky lg:bottom-0 lg:flex lg:h-[calc(100svh-4rem)] lg:min-h-[33rem] lg:flex-col">
          <button
            onClick={onBack}
            className="buy-row ring-in hidden min-h-[3rem] w-full shrink-0 border-b border-ink px-10 text-left text-[0.92rem] font-semibold transition-colors duration-150 hover:bg-ink hover:text-paper lg:block"
          >
            Back to the collection
          </button>

          <div className="buy-text gutter flex min-h-0 flex-1 flex-col pb-8 pt-6 lg:pb-7 lg:pt-8">
            <NameBlock name={product.name} />

            <div className="mt-5 flex shrink-0 flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
              <p className="text-[1.7rem] font-bold tabular-nums tracking-[-0.02em]">{formatPrice(product)}</p>
              <p className="text-[1rem] text-mute">
                {product.colorway}
                {product.badge && (
                  <span className={`ml-3 font-semibold ${product.badge === 'LAST PIECE' ? 'text-signal' : 'text-accent-deep'}`}>
                    {product.badge === 'LAST PIECE' ? 'Last piece' : 'New'}
                  </span>
                )}
              </p>
            </div>

            <p className="mt-4 max-w-[34rem] shrink-0 text-balance text-[1.08rem] leading-relaxed text-ink">{product.description}</p>
          </div>

          {/* Size: required before a piece can go in the bag. */}
          <div className="gutter shrink-0 pb-6 lg:px-0 lg:pb-0">
            <div className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5 pb-3 lg:px-10">
              <span id="size-label" className="text-[1rem] font-bold">Size</span>
              <div className="buy-note">
                <p className={`text-[0.92rem] text-mute [text-wrap:pretty] ${error ? 'buy-yields' : ''}`}>{fit}</p>
                <p role="alert" className="w-full text-[0.95rem] font-semibold text-signal">
                  {error ? 'Choose a size first.' : ''}
                </p>
              </div>
            </div>
            <div
              ref={sizesRef}
              role="radiogroup"
              aria-labelledby="size-label"
              aria-invalid={error}
              onKeyDown={onSizeKey}
              className={`grid grid-cols-5 gap-px border lg:border-x-0 ${error ? 'border-signal bg-signal' : 'border-ink bg-ink'}`}
            >
              {SIZES.map((s, i) => {
                const active = size === s
                return (
                  <button
                    key={s}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    tabIndex={active || (!size && i === 0) ? 0 : -1}
                    onClick={() => chooseSize(s)}
                    className={`gauge-host ring-in h-14 text-[1.15rem] font-bold transition-colors duration-150 lg:h-[var(--buy-size)] ${
                      active ? 'bg-ink text-paper' : 'bg-paper text-ink hover:bg-fog'
                    }`}
                  >
                    <span className={`size-word gauge ${active ? 'gauge-on' : ''}`}>{s}</span>
                  </button>
                )
              })}
            </div>
          </div>

          <div data-action-bar className="sticky bottom-0 z-20 shrink-0 pb-[env(safe-area-inset-bottom)] max-lg:bg-accent-deep lg:static lg:pb-0">
            <button
              onClick={addToBag}
              className="gauge-host gutter ring-in flex h-16 w-full items-center justify-between bg-accent-deep text-left text-white transition-colors duration-150 hover:bg-ink lg:h-[var(--buy-add)]"
              style={{ '--focus': '#ffffff' } as CSSProperties}
            >
              <span className="add-word gauge text-[1.3rem] font-extrabold uppercase tracking-[-0.02em] lg:text-[1.6rem]">
                Add to bag
              </span>
              <span aria-hidden="true" className="text-[1.05rem] font-semibold tabular-nums lg:text-[1.15rem]">
                {size && <span className="mr-3">{size}</span>}
                {formatPrice(product)}
              </span>
            </button>
          </div>
          <button
            onClick={() => onViewInElements(product.id)}
            className="buy-row gutter ring-in min-h-[3.25rem] w-full shrink-0 text-left text-[0.95rem] font-semibold transition-colors duration-150 hover:bg-ink hover:text-paper"
          >
            Try it in the weather
          </button>
        </div>
      </div>
    </section>
  )
}

/** Letters whose stem or curve stands in from the edge of its box, in ems. */
const SIDE = 0.045
const FLUSH = /^[AJTVWXY]/i

/** One line per word, one letter width throughout, each line sized to the column,
 *  or to the height that is left for the block where that is the tighter fit. */
function NameBlock({ name }: { name: string }) {
  const ref = useRef<HTMLHeadingElement>(null)
  const words = name.split(' ')

  useLayoutEffect(() => {
    const h = ref.current
    if (!h) return
    let live = true
    const fit = () => {
      if (!live) return
      // Measured in ems of a fixed probe size, so the result holds at any column
      // width and nothing has to listen for resizes.
      h.dataset.probe = ''
      let ems = 0
      for (const line of h.querySelectorAll<HTMLElement>('[data-word]')) {
        const inset = FLUSH.test(line.textContent ?? '') ? 0 : SIDE
        const em = 100 / (line.getBoundingClientRect().width / 100 - inset)
        line.style.setProperty('--em', em.toFixed(3))
        line.style.marginLeft = `${-inset}em`
        ems += em
      }
      // Height of the block for a width of one: a line and the gap over it are
      // 0.835em, as set in index.css.
      h.style.setProperty('--ratio', ((ems * 0.835) / 100).toFixed(4))
      delete h.dataset.probe
    }
    fit()
    document.fonts.ready.then(fit)
    return () => { live = false }
  }, [name])

  return (
    <h1 ref={ref} className="name-block font-extrabold uppercase tracking-[-0.03em]">
      {words.map(w => (
        <span key={w} data-word className="type-opens">{w}{' '}</span>
      ))}
    </h1>
  )
}

// ── Facts ───────────────────────────────────────────────────────────────────

function Spec({ product }: { product: Product }) {
  // Fit is said beside the sizes, where it is needed. Once is enough.
  const rows = [{ label: 'Colour', value: product.colorway }, ...product.spec.filter(s => s.label !== 'Fit')]
  return (
    <section aria-label={`${product.name}, facts`} className="bg-paper">
      <dl>
        {rows.map(r => (
          <div key={r.label} className="grid grid-cols-[6.5rem_minmax(0,1fr)] items-baseline gap-x-4 gutter border-b border-ink py-4 sm:grid-cols-[12rem_minmax(0,1fr)] lg:grid-cols-2 lg:gap-x-px lg:px-0 lg:py-5">
            <dt className="text-[1.15rem] font-extrabold uppercase leading-none tracking-[-0.01em] [font-stretch:70%] sm:text-[1.5rem] lg:pl-10 lg:text-[2rem]">
              {r.label}
            </dt>
            <dd className="max-w-[38rem] text-balance text-[1.02rem] leading-snug sm:text-[1.2rem] lg:px-10">{r.value}</dd>
          </div>
        ))}
        <div className="grid grid-cols-[6.5rem_minmax(0,1fr)] items-baseline gap-x-4 gutter py-4 sm:grid-cols-[12rem_minmax(0,1fr)] lg:grid-cols-2 lg:gap-x-px lg:px-0 lg:py-5">
          <dt className="text-[1.15rem] font-extrabold uppercase leading-none tracking-[-0.01em] [font-stretch:70%] sm:text-[1.5rem] lg:pl-10 lg:text-[2rem]">
            Style
          </dt>
          <dd className="font-mono text-[1.02rem] lg:px-10">{product.code}</dd>
        </div>
      </dl>
    </section>
  )
}

// ── Previous / next ─────────────────────────────────────────────────────────

const GROUND = { paper: 'bg-paper text-ink', fog: 'bg-fog text-ink', ink: 'bg-ink text-paper' } as const

function Neighbours({ product, onOpen }: { product: Product; onOpen: (id: string) => void }) {
  const at = PRODUCTS.findIndex(p => p.id === product.id)
  const prev = PRODUCTS[(at - 1 + PRODUCTS.length) % PRODUCTS.length]
  const next = PRODUCTS[(at + 1) % PRODUCTS.length]
  return (
    <nav aria-label="Other pieces" className="safe-x grid grid-cols-[2fr_3fr] gap-px border-t border-ink bg-ink lg:grid-cols-[5fr_7fr]">
      <Neighbour piece={prev} word="Previous" onOpen={onOpen} />
      <Neighbour piece={next} word="Next" onOpen={onOpen} />
    </nav>
  )
}

function Neighbour({ piece, word, onOpen }: { piece: Product; word: string; onOpen: (id: string) => void }) {
  return (
    <article className={`piece relative flex flex-col ${GROUND[piece.ground]}`}>
      <div className="relative min-h-[clamp(15rem,64cqw,36rem)] flex-1 overflow-hidden">
        <AssetPlate
          src={piece.renders.front}
          label={`${piece.code} / FRONT`}
          className="!absolute inset-0"
          imgStyle={{ scale: String(piece.zoom) }}
        />
        <AssetPlate
          src={piece.renders.back}
          label={`${piece.code} / BACK`}
          tone={piece.ground}
          className="wipe !absolute inset-0"
          imgStyle={{ scale: String(piece.zoom) }}
        />
      </div>
      <div className="px-4 pb-5 pt-4 lg:px-10 lg:pb-8">
        <button
          type="button"
          onClick={() => onOpen(piece.id)}
          aria-label={`${word} piece, ${piece.name}`}
          className="piece-open text-left"
        >
          <span className="block text-[0.95rem] font-semibold">{word}</span>
          <span className="gauge piece-name mt-1 block font-extrabold uppercase leading-[0.92] tracking-[-0.025em]">
            {piece.name}
          </span>
        </button>
      </div>
    </article>
  )
}
