// FILE: src/components/FolioBar.tsx
// The one line of small print each page carries about its pictures. Said once,
// between the pictures and whatever follows them. These pages show samples only;
// the campaign photographs are on the home page, which says what they are.
// A page with something else to be plain about says it here too, in the same voice.

import type { ReactNode } from 'react'

export interface FolioBarProps {
  /** Page the line belongs to; names the landmark for assistive tech. */
  section: string
  tone?: 'paper' | 'ink'
  /** A note of the page's own, said before the one about the pictures. */
  children?: ReactNode
}

export function FolioBar({ section, tone = 'paper', children }: FolioBarProps) {
  return (
    <aside
      aria-label={`${section}: about the pictures`}
      className={`gutter border-t py-5 ${
        tone === 'ink' ? 'border-white/25 bg-ink text-paper/75' : 'border-ink bg-paper text-mute'
      }`}
    >
      {children && <p className="mb-2 max-w-[60rem] text-pretty text-[1rem] leading-relaxed">{children}</p>}
      <p className="max-w-[60rem] text-pretty text-[0.92rem] leading-relaxed">
        The garments shown are digital samples, rendered from their own sewing patterns.
      </p>
    </aside>
  )
}
