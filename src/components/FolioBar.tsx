// FILE: src/components/FolioBar.tsx
// The one line of small print each page carries about its pictures. Said once,
// between the pictures and whatever follows them. These pages show samples only;
// the campaign photographs are on the home page, which says what they are.

export interface FolioBarProps {
  /** Page the line belongs to; names the landmark for assistive tech. */
  section: string
  tone?: 'paper' | 'ink'
}

export function FolioBar({ section, tone = 'paper' }: FolioBarProps) {
  return (
    <aside
      aria-label={`${section}: about the pictures`}
      className={`border-t px-4 py-5 sm:px-6 lg:px-10 ${
        tone === 'ink' ? 'border-white/25 bg-ink text-paper/75' : 'border-ink bg-paper text-mute'
      }`}
    >
      <p className="max-w-[60rem] text-[0.92rem] leading-relaxed">
        The garments shown are digital samples, rendered from their own sewing patterns.
      </p>
    </aside>
  )
}
