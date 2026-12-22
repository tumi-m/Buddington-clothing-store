// FILE: src/components/FolioFooter.tsx
// The last line of a page: who, where from, and nothing to click. Set left so
// the sound control, which lives in the right corner, never lands on it.

export interface FolioFooterProps {
  tone?: 'paper' | 'ink'
}

export function FolioFooter({ tone = 'ink' }: FolioFooterProps) {
  const ink = tone === 'ink'
  return (
    <footer
      className={`flex flex-col gap-x-10 gap-y-1.5 border-t px-4 pb-7 pt-6 pr-16 text-[0.92rem] sm:flex-row sm:items-baseline sm:px-6 lg:px-10 ${
        ink ? 'border-white/25 bg-ink text-paper/75' : 'border-ink bg-paper text-mute'
      }`}
    >
      <span className={`text-[1.05rem] font-extrabold uppercase tracking-[-0.02em] [font-stretch:112%] ${ink ? 'text-paper' : 'text-ink'}`}>
        Buddington
      </span>
      <span>Est. Cape Town MCMLXXXIV</span>
      <span>Cape Town to Tokyo</span>
      <span className="font-jp" lang="ja">バディントン</span>
    </footer>
  )
}
