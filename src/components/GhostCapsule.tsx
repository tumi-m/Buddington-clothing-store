// FILE: src/components/GhostCapsule.tsx
// GHOST. The capsule's idea is the layout: every picture is cut into upright
// strips, every other one in photographic negative and knocked out of line, so
// the outline breaks exactly where something would look for it. The strips are
// the page's, not the garment's, and the page says so. Rest on a piece (hover,
// focus or tap), or press "See it whole" under it, and the strips close up.
// The first piece arrives whole, for as long as it takes to see what it is, and
// then the strips come down over it. The strips crowd together at the middle of each field, where the garment is.
// The page ends as it began, in letters cut by strips, on its way outside.

import { useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties, ReactNode } from 'react'
import { GHOST_PIECES, formatPrice, type GhostPiece } from '../data/products'
import { useCart } from '../cart/CartContext'
import { AssetPlate } from './AssetPlate'
import { FolioBar } from './FolioBar'
import { FolioFooter } from './FolioFooter'

/**
 * A hard-edged mask that is opaque on the negative strips. --shut (1 to 0)
 * scales every strip to nothing, which is what puts the garment back together.
 * `crowd` is how much finer the strips are at the centre than at the edges.
 */
function stripMask(strips: number, crowd: number): string {
  const edge = (i: number) => {
    const t = i / (strips * 2)
    return 100 * (t + (crowd * Math.sin(2 * Math.PI * t)) / (2 * Math.PI))
  }
  const stops: string[] = []
  for (let i = 0; i < strips; i++) {
    const from = edge(i * 2 + 1)
    const width = edge(i * 2 + 2) - from
    const end = `calc(${from.toFixed(3)}% + ${width.toFixed(3)}% * var(--shut))`
    stops.push(`transparent ${from.toFixed(3)}%`, `#000 ${from.toFixed(3)}%`, `#000 ${end}`, `transparent ${end}`)
  }
  return `linear-gradient(90deg, ${stops.join(', ')})`
}

interface StripsProps {
  piece: GhostPiece
  whole: boolean
  onToggle: () => void
  strips: number
  crowd?: number
  className?: string
  /** Shown whole for a moment before the strips come down. */
  arrives?: boolean
  /** Drawn in both tones, so it is cut by the strips along with the garment. */
  children?: ReactNode
}

/** How long the first piece is seen in one piece, once there is a picture of it. */
const SEEN_MS = 1100

function Strips({ piece, whole, onToggle, strips, crowd = 0.7, className = '', arrives = false, children }: StripsProps) {
  const root = useRef<HTMLButtonElement>(null)
  // Under reduced motion the strips are simply there.
  const [arriving, setArriving] = useState(() => arrives && !window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  useEffect(() => {
    if (!arriving) return
    let timer = 0
    let gone = false
    const seen = () => { if (!gone) timer = window.setTimeout(() => setArriving(false), SEEN_MS) }
    const img = root.current?.querySelector('img')
    if (img) img.decode().then(seen, seen)
    else seen()
    return () => { gone = true; window.clearTimeout(timer) }
  }, [arriving])
  const mask = useMemo(() => stripMask(strips, crowd), [strips, crowd])
  return (
    <button
      ref={root}
      type="button"
      aria-pressed={whole}
      aria-label={`Show ${piece.name} whole`}
      onClick={onToggle}
      className={`strips ring-in relative block w-full overflow-hidden bg-paper text-left ${whole || arriving ? 'is-whole' : ''} ${arrives ? 'strips-arrive' : ''} ${className}`}
    >
      <span className="absolute inset-0 block text-ink">
        {children}
        <AssetPlate src={piece.renders.front} label={piece.code} eager className="strips-garment !absolute inset-0" imgStyle={{ scale: String(piece.zoom) }} />
      </span>
      <span
        aria-hidden="true"
        className="strips-negative absolute inset-0 block bg-ink text-paper"
        style={{ maskImage: mask, WebkitMaskImage: mask } as CSSProperties}
      >
        {children}
        <AssetPlate src={piece.renders.front} label={piece.code} eager className="strips-garment !absolute inset-0" imgStyle={{ scale: String(piece.zoom) }} />
      </span>
    </button>
  )
}

interface TicketProps {
  piece: GhostPiece
  whole: boolean
  onToggle: () => void
  /** One row from 768px up. Otherwise the name and price stand over the two controls. */
  wide?: boolean
}

function Ticket({ piece, whole, onToggle, wide = false }: TicketProps) {
  const { addItem } = useCart()
  const add = () =>
    addItem({
      id: piece.id, code: piece.code, name: piece.name,
      price: piece.price, currency: piece.currency, image: piece.renders.front,
    })
  return (
    <div className={`safe-x flex flex-col bg-ink text-paper ${wide ? 'md:min-h-[6rem] md:flex-row' : ''}`}>
      <div className="gutter flex min-w-0 flex-1 items-center justify-between gap-4 py-4">
        <div className="min-w-0">
          <h2 className={`font-extrabold uppercase leading-none tracking-[-0.025em] [font-stretch:70%] [word-spacing:0.1em] ${wide ? 'text-[clamp(1.6rem,3.2vw,2.9rem)]' : 'text-[clamp(1.4rem,2.3vw,2.1rem)]'}`}>
            {piece.name}
          </h2>
          <p className="mt-1.5 font-mono text-[0.82rem] leading-none text-paper/75">{piece.code}</p>
        </div>
        <p className="shrink-0 text-[1.15rem] font-semibold tabular-nums lg:text-[1.35rem]">{formatPrice(piece)}</p>
      </div>
      <div className={`grid min-h-[4rem] shrink-0 grid-cols-[auto_minmax(0,1fr)] ${wide ? 'md:grid-cols-[auto_15rem]' : 'lg:grid-cols-2'}`}>
        <button
          type="button"
          onClick={onToggle}
          aria-pressed={whole}
          aria-label={`See it whole: ${piece.name}`}
          className={`ring-in flex items-center gap-2.5 whitespace-nowrap border-t border-white/25 px-4 text-left text-[1rem] font-bold transition-colors duration-150 ${wide ? 'sm:px-6 md:border-l md:border-t-0 lg:px-8' : 'lg:px-10'} ${
            whole ? 'bg-paper text-ink' : 'hover:bg-white/10'
          }`}
        >
          <span aria-hidden="true" className="strip-mark" />
          See it whole
        </button>
        <button
          type="button"
          onClick={add}
          aria-label={`Add to bag: ${piece.name}`}
          className="gauge-host ring-in flex items-center whitespace-nowrap bg-accent-deep px-4 text-left text-white transition-colors duration-150 hover:bg-paper hover:text-ink lg:px-8"
        >
          <span className="add-word gauge text-[1.15rem] font-extrabold uppercase tracking-[-0.02em] min-[360px]:text-[1.3rem]">Add to bag</span>
        </button>
      </div>
    </div>
  )
}

/** A piece and its ticket. Either of them can close the strips. */
function Piece({ piece, wide, ...field }: Omit<StripsProps, 'whole' | 'onToggle'> & { wide?: boolean }) {
  const [whole, setWhole] = useState(false)
  const toggle = () => setWhole(w => !w)
  return (
    <>
      <Strips piece={piece} whole={whole} onToggle={toggle} {...field} />
      <Ticket piece={piece} whole={whole} onToggle={toggle} wide={wide} />
    </>
  )
}

/**
 * The way out of the page. The strips are here too, but broad in the middle and
 * fine at the edges, as if they were on their way apart, and on the cobalt that
 * the other pages end on. Reaching for the button closes them.
 */
function Ending({ piece, onTry }: { piece: GhostPiece; onTry: () => void }) {
  const mask = useMemo(() => stripMask(7, -0.2), [])
  const words = <span className="ghost-end"><span>Now</span><span>move.</span></span>
  return (
    <section aria-label="Now move" className="ends bg-accent-deep text-white">
      <h2 className="strips relative overflow-hidden" aria-label="Now move.">
        <span aria-hidden="true">{words}</span>
        <span
          aria-hidden="true"
          className="strips-negative absolute inset-0 block bg-paper text-accent-deep"
          style={{ maskImage: mask, WebkitMaskImage: mask } as CSSProperties}
        >
          {words}
        </span>
      </h2>
      <div className="gutter flex flex-col items-start gap-6 pb-10 pt-8 lg:flex-row lg:items-end lg:justify-between lg:pb-10 lg:pt-10">
        <p className="max-w-[34rem] text-pretty text-[1.05rem] leading-relaxed">
          The print is on the cloth, so it moves when the cloth does. Take the {piece.name} out in
          wind, rain, snow or hail.
        </p>
        <button
          type="button"
          onClick={onTry}
          aria-label={`Try it in the weather: ${piece.name}`}
          className="min-h-[3.5rem] shrink-0 bg-paper px-8 text-[1.05rem] font-bold text-ink transition-colors duration-150 hover:bg-ink hover:text-paper"
        >
          Try it in the weather
        </button>
      </div>
    </section>
  )
}

export interface GhostCapsuleProps {
  onViewInElements: (garmentId: string) => void
}

export function GhostCapsule({ onViewInElements }: GhostCapsuleProps) {
  const [shell, hood, trouser] = GHOST_PIECES
  return (
    <div className="bg-ink text-paper">
      <h1 className="sr-only">Ghost // A41</h1>

      {/* The picture and its ticket fill the first screen between them. */}
      <Piece piece={shell} wide arrives strips={11} crowd={0.8} className="h-[calc(100svh-4rem-8.8rem)] min-h-[26rem] md:h-[calc(100svh-4rem-6.1rem)]">
        <span aria-hidden="true" className="ghost-title">Ghost</span>
      </Piece>

      <section className="gutter grid gap-x-px gap-y-10 border-t border-white/25 py-16 lg:grid-cols-12 lg:py-28">
        <p className="text-balance font-bold leading-[1.02] tracking-[-0.025em] lg:col-span-8" style={{ fontSize: 'clamp(1.9rem, 4.3vw, 4.4rem)' }}>
          A sub-line that breaks silhouette against the gaze of machines: tonal dazzle,
          interference, and negative space worn as armour.
        </p>
        <p className="max-w-[24rem] self-end text-pretty text-[1.05rem] leading-relaxed text-paper/80 lg:col-span-4 lg:pl-10">
          The strips are only on this page. They turn half of each picture negative, so its outline
          breaks where a machine would look for it. The garment under them is in one piece: rest on
          it, or press <span className="whitespace-nowrap">See it whole.</span>
        </p>
      </section>

      <div className="safe-x border-t border-white/25">
        <div className="ghost-pair grid gap-px bg-white/25 md:grid-cols-12">
          <div className="flex flex-col bg-ink md:col-span-7">
            <Piece piece={hood} strips={8} crowd={0.62} className="h-[clamp(24rem,88svh,52rem)]" />
          </div>
          <div className="flex flex-col bg-ink md:col-span-5">
            <Piece piece={trouser} strips={5} crowd={0.4} className="h-[clamp(24rem,88svh,52rem)]" />
          </div>
        </div>
      </div>

      {/* The honesty line: said plainly, before the page's last word and not as it. */}
      <FolioBar section="Ghost" tone="ink">
        Ghost is an aesthetic homage to adversarial fashion, not a guaranteed defeat of computer
        vision.
      </FolioBar>
      <Ending piece={shell} onTry={() => onViewInElements(shell.id)} />
      <FolioFooter tone="ink" />
    </div>
  )
}
