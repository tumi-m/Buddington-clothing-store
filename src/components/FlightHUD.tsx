// FILE: src/components/FlightHUD.tsx
// What the flight says while it happens: one line per chapter, set large over
// the darkest part of the picture, and a cue to begin. The log and the skip
// control live in the instrument strip with everything else.

import { useEffect, useRef, useState } from 'react'
import type { MutableRefObject } from 'react'

export const CHAPTERS: readonly { name: string; line: string }[] = [
  { name: 'The sky', line: 'It starts over the mountain.' },
  { name: 'The descent', line: 'It comes down across the water.' },
  { name: 'The ground', line: 'It goes through the grass.' },
  { name: 'The current', line: 'It meets the machine.' },
  { name: 'The garment', line: 'The wearer stands still.' },
]

interface FlightHUDProps {
  progress: MutableRefObject<number>
  done: boolean
  /** Current chapter index 0–4. */
  chapter: number
}

export function FlightHUD({ progress, done, chapter }: FlightHUDProps) {
  const cue = useRef<HTMLParagraphElement>(null)
  // Touch devices swipe; pointers scroll. It does not change mid-flight.
  const [verb] = useState(() => (window.matchMedia('(pointer: coarse)').matches ? 'Swipe up' : 'Scroll'))

  useEffect(() => {
    if (done) return
    let raf = 0
    const tick = () => {
      if (cue.current) cue.current.style.opacity = progress.current < 0.02 ? '1' : '0'
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [progress, done])

  return (
    <div className="xp-hud" data-done={done || undefined} aria-hidden={done}>
      <div className="xp-lines">
        {CHAPTERS.map((c, i) => (
          <p key={c.name} className="xp-line" data-state={i === chapter ? 'on' : i < chapter ? 'past' : 'next'} aria-hidden={i !== chapter}>
            {c.line}
          </p>
        ))}
      </div>
      <p ref={cue} className="xp-cue">{verb} to follow the wind</p>
    </div>
  )
}
