// FILE: src/components/FolioFooter.tsx
// The last line of a page: who and where from. On phones it also carries the
// sound control, as a ruled row; from 768px up that is a cell of the bar.

import { SoundRow } from './MusicDock'

export interface FolioFooterProps {
  tone?: 'paper' | 'ink'
}

export function FolioFooter({ tone = 'ink' }: FolioFooterProps) {
  const ink = tone === 'ink'
  return (
    <footer className={`border-t ${ink ? 'border-white/25 bg-ink text-paper/75' : 'border-ink bg-paper text-mute'}`}>
      <div className="flex flex-col gap-x-10 gap-y-1.5 px-4 pb-7 pt-6 text-[0.92rem] sm:flex-row sm:flex-wrap sm:items-baseline sm:px-6 lg:px-10">
        <span className={`text-[1.05rem] font-extrabold uppercase tracking-[-0.02em] [font-stretch:112%] ${ink ? 'text-paper' : 'text-ink'}`}>
          Buddington
        </span>
        <span>Est. Cape Town MCMLXXXIV</span>
        <span>Cape Town to Tokyo</span>
        <span className="font-jp" lang="ja">バディントン</span>
      </div>
      <div className="bg-ink"><SoundRow /></div>
    </footer>
  )
}
