// FILE: src/components/GhostCapsule.tsx
// GHOST. The capsule's idea is the layout: every garment is cut into upright
// strips, every other one in photographic negative and knocked out of line, so
// the outline breaks exactly where something would look for it. Rest on a piece
// (hover, focus or tap) and the strips close up and it is whole again.
// The strips crowd together at the middle of each field, where the garment is.

import { useMemo, useState } from 'react'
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
  strips: number
  crowd?: number
  className?: string
  /** Drawn in both tones, so it is cut by the strips along with the garment. */
  children?: ReactNode
}

function Strips({ piece, strips, crowd = 0.7, className = '', children }: StripsProps) {
  const [whole, setWhole] = useState(false)
  const mask = useMemo(() => stripMask(strips, crowd), [strips, crowd])
  return (
    <button
      type="button"
      aria-pressed={whole}
      aria-label={`Show ${piece.name} whole`}
      onClick={() => setWhole(w => !w)}
      className={`strips ring-in relative block w-full overflow-hidden bg-paper text-left ${whole ? 'is-whole' : ''} ${className}`}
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

function Ticket({ piece, wide = false }: { piece: GhostPiece; wide?: boolean }) {
  const { addItem } = useCart()
  const add = () =>
    addItem({
      id: piece.id, code: piece.code, name: piece.name,
      price: piece.price, currency: piece.currency, image: piece.renders.front,
    })
  return (
    <div className={`safe-x flex flex-col items-stretch bg-ink text-paper sm:min-h-[6rem] sm:flex-row ${wide ? '' : 'md:max-lg:flex-col'}`}>
      <div className="gutter flex min-w-0 flex-1 items-center justify-between gap-4 py-4">
        <div className="min-w-0">
          <h2 className={`font-extrabold uppercase leading-none tracking-[-0.025em] [font-stretch:70%] [word-spacing:0.1em] ${wide ? 'text-[clamp(1.6rem,3.2vw,2.9rem)]' : 'text-[clamp(1.4rem,2.3vw,2.1rem)]'}`}>
            {piece.name}
          </h2>
          <p className="mt-1.5 font-mono text-[0.82rem] leading-none text-paper/75">{piece.code}</p>
        </div>
        <p className="shrink-0 text-[1.15rem] font-semibold tabular-nums lg:text-[1.35rem]">{formatPrice(piece)}</p>
      </div>
      <button
        type="button"
        onClick={add}
        aria-label={`Add ${piece.name} to bag`}
        className={`ring-in min-h-[3.25rem] shrink-0 border-t border-white/25 px-4 text-left text-[1rem] font-bold transition-colors duration-150 hover:bg-accent-deep sm:border-l sm:border-t-0 sm:px-8 ${wide ? 'lg:w-[16rem]' : 'md:max-lg:border-l-0 md:max-lg:border-t md:max-lg:px-6'}`}
      >
        Add to bag
      </button>
    </div>
  )
}

export function GhostCapsule() {
  const [shell, hood, trouser] = GHOST_PIECES
  return (
    <div className="bg-ink text-paper">
      <h1 className="sr-only">Ghost // A41</h1>

      <Strips piece={shell} strips={11} crowd={0.8} className="h-[calc(100svh-4rem-8rem)] min-h-[26rem] sm:h-[calc(100svh-4rem-6rem)]">
        <span aria-hidden="true" className="ghost-title">Ghost</span>
      </Strips>
      <Ticket piece={shell} wide />

      <section className="gutter grid gap-x-px gap-y-10 border-t border-white/25 py-16 lg:grid-cols-12 lg:py-28">
        <p className="text-balance font-bold leading-[1.02] tracking-[-0.025em] lg:col-span-8" style={{ fontSize: 'clamp(1.9rem, 4.3vw, 4.4rem)' }}>
          A sub-line that breaks silhouette against the gaze of machines: tonal dazzle,
          interference, and negative space worn as armour.
        </p>
        <p className="max-w-[24rem] self-end text-[1.05rem] leading-relaxed text-paper/80 lg:col-span-4 lg:pl-10">
          Each piece is cut into strips, every other one in negative, so its outline breaks where a
          machine would look for it. Rest on a piece, or tap it, and it comes back together.
        </p>
      </section>

      <div className="safe-x border-t border-white/25">
        <div className="grid gap-px bg-white/25 md:grid-cols-12">
          <div className="flex flex-col bg-ink md:col-span-7">
            <Strips piece={hood} strips={8} crowd={0.62} className="h-[clamp(24rem,88svh,52rem)]" />
            <Ticket piece={hood} />
          </div>
          <div className="flex flex-col bg-ink md:col-span-5">
            <Strips piece={trouser} strips={5} crowd={0.4} className="h-[clamp(24rem,88svh,52rem)]" />
            <Ticket piece={trouser} />
          </div>
        </div>
      </div>

      {/* The honesty line, said at the size of a claim. */}
      <p className="gutter border-t border-white/25 py-16 font-bold leading-[1.08] tracking-[-0.02em] text-accent-light lg:py-28" style={{ fontSize: 'clamp(1.7rem, 4.3vw, 4.4rem)' }}>
        <span className="block max-w-[27ch] text-balance">
          Ghost is an aesthetic homage to adversarial fashion, not a guaranteed defeat of computer
          vision.
        </span>
      </p>

      <FolioBar section="Ghost" tone="ink" />
      <FolioFooter tone="ink" />
    </div>
  )
}
