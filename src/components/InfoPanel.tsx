// FILE: src/components/InfoPanel.tsx
// How the thing on screen is made. Every number here is a property of the code
// that is running, and should be changed when the code is.

import { useRef } from 'react'
import { useDialogFocus } from '../hooks/useDialogFocus'

interface InfoPanelProps {
  onClose: () => void
}

const FACTS: readonly { head: string; body: string }[] = [
  {
    head: 'It is sewn',
    body: 'Each garment starts as flat pattern pieces, cut in code. They are placed round a body, sewn at the seams and left to fall. The folds you see are where the cloth settled.',
  },
  {
    head: 'It is worn',
    body: 'The wearer is 22 capsules that the cloth can feel and the camera cannot see. A few hundred points of the garment are solved 300 times a second; the rest follow.',
  },
  {
    head: 'There is one wind',
    body: 'Grass, water, rain and cloth read the same wind. Watch a gust cross the field and you can see when it will arrive. The name of the piece widens with the air speed at its chest.',
  },
  {
    head: 'It is not a photograph',
    body: 'These are digital samples. Colour and drape are close to the pattern, but cloth on a body is the only honest fitting.',
  },
]

export function InfoPanel({ onClose }: InfoPanelProps) {
  const panel = useRef<HTMLDivElement>(null)
  useDialogFocus(panel, true)
  return (
    <div className="xp-info" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby="xp-info-title"
        onKeyDown={e => {
          if (e.key !== 'Escape') return
          // Close this, not the whole view behind it.
          e.stopPropagation()
          onClose()
        }}
      >
        <header>
          <h2 id="xp-info-title">How it works</h2>
          <button type="button" className="ring-in" onClick={onClose}>Close</button>
        </header>
        <dl>
          {FACTS.map(f => (
            <div key={f.head}>
              <dt>{f.head}</dt>
              <dd>{f.body}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  )
}
