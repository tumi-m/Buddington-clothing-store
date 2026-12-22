// FILE: src/components/GarmentStrip.tsx
// The rail: every piece in the collection, small, in the order it hangs. Swipe
// it, click it, or walk it with the arrow keys; the piece in the field changes.

import { useEffect, useRef } from 'react'
import type { KeyboardEvent } from 'react'
import type { Garment } from '../data/garments'

interface GarmentStripProps {
  garments: Garment[]
  selectedId: string
  /** Pieces that have stood six seconds at gale. They carry a tick. */
  held: string[]
  onSelect: (id: string) => void
}

export function GarmentStrip({ garments, selectedId, held, onSelect }: GarmentStripProps) {
  const rail = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = rail.current?.querySelector<HTMLElement>('[aria-selected="true"]')
    if (!el || !rail.current) return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    rail.current.scrollTo({
      left: el.offsetLeft - (rail.current.clientWidth - el.clientWidth) / 2,
      behavior: still ? 'auto' : 'smooth',
    })
  }, [selectedId])

  const onKey = (e: KeyboardEvent) => {
    const by = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!by) return
    e.preventDefault()
    const i = garments.findIndex(g => g.id === selectedId)
    const next = garments[(i + by + garments.length) % garments.length]
    onSelect(next.id)
    rail.current?.querySelector<HTMLElement>(`[data-id="${next.id}"]`)?.focus({ preventScroll: true })
  }

  return (
    <div ref={rail} className="xp-rail" role="listbox" aria-label="Pieces" aria-orientation="horizontal" onKeyDown={onKey}>
      {garments.map(g => {
        const on = g.id === selectedId
        return (
          <button
            key={g.id}
            type="button"
            role="option"
            data-id={g.id}
            aria-selected={on}
            aria-label={held.includes(g.id) ? `${g.name}, held at gale` : g.name}
            data-held={held.includes(g.id) || undefined}
            tabIndex={on ? 0 : -1}
            onClick={() => onSelect(g.id)}
            className="xp-piece ring-in"
          >
            <img src={g.thumb} alt="" width={96} height={120} loading="lazy" decoding="async" />
          </button>
        )
      })}
    </div>
  )
}
