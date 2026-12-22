// FILE: src/components/Nav.tsx
// The one bar. Ink, square, cut into cells by hairlines, the same on every
// page. The cell for the current page is a solid cobalt block with its type
// open; the rest sit closed, in white, and open under the pointer. No other
// word takes a colour: in a bar, colour means "you are here". No menu: every
// control stays on screen from 320px up, because the width axis can close far
// enough. From 768px the sound control is a cell too, except in the field,
// where it hangs in the corner of the picture.
// No router: this switches App's view state.

import { useEffect, useRef, useState } from 'react'
import type { View } from '../types'
import { useCart } from '../cart/CartContext'
import { SoundCell } from './MusicDock'

export interface NavProps {
  view: View
  onNavigate: (v: View) => void
  /** Kept for callers. There is one bar now, so both values draw the same thing. */
  tone?: 'default' | 'loud'
}

function useBagBump(count: number): boolean {
  // Bump the bag when the count actually rises, not on every render and not
  // on first paint for a bag restored from storage.
  const [bump, setBump] = useState(false)
  const prevCount = useRef(count)
  useEffect(() => {
    if (count > prevCount.current) {
      setBump(true)
      const id = window.setTimeout(() => setBump(false), 460)
      prevCount.current = count
      return () => window.clearTimeout(id)
    }
    prevCount.current = count
  }, [count])
  return bump
}

const CELL =
  'gauge-host ring-in flex min-w-[2.75rem] shrink-0 items-center border-l border-white/20 px-[7px] ' +
  'min-[360px]:px-[8.5px] md:px-[calc(1rem-var(--pinch))] lg:px-6 text-[0.8rem] min-[360px]:text-[0.86rem] md:text-[1rem] ' +
  'font-bold uppercase tracking-[-0.01em] transition-colors duration-150'

interface NavCellProps {
  current: boolean
  onClick: () => void
  word: string
}

function NavCell({ current, onClick, word }: NavCellProps) {
  const ground = current ? 'bg-accent-deep text-white' : 'hover:bg-white/10'
  return (
    <button
      onClick={onClick}
      aria-current={current ? 'page' : undefined}
      className={`${CELL} ${ground}`}
    >
      <span data-hold={word} className="nav-word gauge-hold">
        <span className={`gauge whitespace-nowrap ${current ? 'gauge-on' : ''}`}>{word}</span>
      </span>
    </button>
  )
}

export function Nav({ view, onNavigate }: NavProps) {
  const { count, open } = useCart()
  const bump = useBagBump(count)

  return (
    <header className="nav-bar sticky top-0 z-40 bg-ink text-paper">
      <div className="safe-x flex h-16 items-stretch">
        <button
          onClick={() => onNavigate('home')}
          aria-label="Buddington, home"
          aria-current={view === 'home' ? 'page' : undefined}
          className="gauge-host ring-in flex shrink-0 items-center pl-2.5 pr-2 min-[360px]:pl-4 md:px-[calc(1.5rem-2*var(--pinch))] lg:px-10"
        >
          <span className="nav-mark gauge text-[0.86rem] font-extrabold uppercase tracking-[-0.02em] min-[360px]:text-[0.95rem] md:text-[1.35rem]">
            Buddington
          </span>
        </button>

        <div className="ml-auto flex items-stretch">
          {view !== 'experience' && <SoundCell />}
          <nav aria-label="Site" className="flex items-stretch">
            <NavCell
              word="Collection"
              current={view === 'shop' || view === 'product'}
              onClick={() => onNavigate('shop')}
            />
            <NavCell word="Ghost" current={view === 'ghost'} onClick={() => onNavigate('ghost')} />
            <NavCell word="Experience" current={view === 'experience'} onClick={() => onNavigate('experience')} />
            <button
              onClick={open}
              data-bag-button
              aria-label={`Open bag, ${count} item${count === 1 ? '' : 's'}`}
              className={`${CELL} nav-bag justify-center gap-[0.35em] md:min-w-[6rem] ${
                count > 0 ? 'bg-paper text-ink hover:bg-accent-light' : 'hover:bg-white/10'
              } ${bump ? 'bump' : ''}`}
            >
              Bag{count > 0 && <span className="tabular-nums">{count}</span>}
            </button>
          </nav>
        </div>
      </div>
      {/* Reading progress. scaleX comes from --sp on the scroll container
          (useScrollChrome), so it costs no renders. */}
      <div className="scroll-rail absolute inset-x-0 bottom-0 h-[3px] bg-accent-light" aria-hidden="true" />
    </header>
  )
}
