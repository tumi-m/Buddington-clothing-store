// FILE: src/components/MusicDock.tsx
// The sound dock: a small SOUND control in a bottom corner of every view, which
// opens a panel to connect Spotify or Apple Music, or paste a link. Mounted once
// beside <App/> (main.tsx), never inside a view, so playback survives every
// navigation. The panel is hidden rather than unmounted when closed, because
// the embed player inside it is what is making the sound.
// At rest it is one ink square flush in the corner, so it covers as little of a
// page as a control can; its name slides out on hover or focus. The panel is
// ruled like the bag: ink head, two provider cells, hairlines between sections.

import { useEffect, useRef, useState } from 'react'
import { embedHeight, parseMusicLink, type MusicLink, type MusicProvider } from '../music/links'
import { useMusic } from '../music/MusicContext'
import type { PlaylistRow, SessionStatus } from '../music/types'

const PROVIDER_NAME: Record<MusicProvider, string> = { spotify: 'Spotify', apple: 'Apple Music' }

const HOUSE_MIX: Record<MusicProvider, MusicLink | null> = {
  spotify: parseMusicLink(import.meta.env.VITE_SPOTIFY_HOUSE_PLAYLIST ?? ''),
  apple: parseMusicLink(import.meta.env.VITE_APPLE_MUSIC_HOUSE_PLAYLIST ?? ''),
}

function linkLabel(link: MusicLink): string {
  return `${PROVIDER_NAME[link.provider]} ${link.kind}`
}

const TITLE = 'font-extrabold uppercase tracking-[-0.02em] [word-spacing:0.08em]'
const textButton =
  'min-h-[2.75rem] text-[0.92rem] font-semibold underline decoration-1 underline-offset-4 transition-colors duration-150 hover:text-accent-deep'
const DOCK_CELL =
  'ring-in grid h-11 min-w-[2.75rem] place-items-center text-paper transition-colors duration-150 hover:bg-accent-deep'

export function MusicDock() {
  const m = useMusic()
  const panelRef = useRef<HTMLElement>(null)
  const pillRef = useRef<HTMLButtonElement>(null)
  const immersive = m.placement === 'immersive'
  const np = m.nowPlaying

  // Closed ≠ unmounted: keep it out of the tab order and the a11y tree instead.
  useEffect(() => {
    const panel = panelRef.current
    if (!panel) return
    panel.toggleAttribute('inert', !m.open)
    if (m.open) panel.focus({ preventScroll: true })
  }, [m.open])

  useEffect(() => {
    if (!m.open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      m.setOpen(false)
      pillRef.current?.focus()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [m.open, m.setOpen])

  const playingText = np ? `${np.title}, ${np.artist}` : m.embed ? linkLabel(m.embed) : null
  const playing = np ? np.playing : Boolean(m.embed)

  const transport = np && (
    <>
      <button onClick={m.togglePlayback} aria-label={np.playing ? 'Pause' : 'Play'} className={DOCK_CELL}>
        <svg viewBox="0 0 12 12" className="h-3 w-3" fill="currentColor" aria-hidden="true">
          <path d={np.playing ? 'M1 0h3.4v12H1zM7.6 0H11v12H7.6z' : 'M1.5 0L11.5 6 1.5 12z'} />
        </svg>
      </button>
      <button onClick={m.nextTrack} aria-label="Next track" className={DOCK_CELL}>
        <svg viewBox="0 0 12 12" className="h-3 w-3" fill="currentColor" aria-hidden="true">
          <path d="M0 0l7.6 6L0 12zM8.6 0H12v12H8.6z" />
        </svg>
      </button>
    </>
  )

  return (
    <div
      className={`sound-dock pointer-events-none fixed z-[55] flex flex-col ${
        immersive
          ? 'hangs left-0 items-start'
          : 'bottom-[env(safe-area-inset-bottom)] right-0 items-end'
      }`}
    >
      <section
        ref={panelRef}
        id="sound-panel"
        tabIndex={-1}
        aria-label="Sound"
        aria-hidden={!m.open}
        className={`sound-panel flex w-screen flex-col border border-ink bg-paper text-ink outline-none sm:w-[25rem] ${
          immersive ? 'max-h-[min(36rem,calc(100dvh-7rem))] sm:border-l-0' : 'max-h-[min(36rem,calc(100dvh-7rem))] sm:border-r-0'
        } ${m.open ? 'is-open pointer-events-auto' : ''}`}
      >
        <header className="flex h-14 shrink-0 items-stretch justify-between bg-ink text-paper">
          <h2 className={`flex items-center px-4 text-[1.2rem] [font-stretch:112%] sm:px-5 ${TITLE}`}>Sound</h2>
          <button
            onClick={() => {
              m.setOpen(false)
              pillRef.current?.focus()
            }}
            aria-label="Close sound"
            className="ring-in border-l border-white/20 px-5 text-[0.95rem] font-bold uppercase tracking-[-0.01em] transition-colors duration-150 hover:bg-white/10"
          >
            Close
          </button>
        </header>

        <div className="grid shrink-0 grid-cols-2 gap-px border-b border-ink bg-ink">
          {(['spotify', 'apple'] as const).map((t) => (
            <button
              key={t}
              onClick={() => m.setTab(t)}
              aria-pressed={m.tab === t}
              className={`gauge-host ring-in h-12 px-4 text-left text-[1rem] font-bold transition-colors duration-150 sm:px-5 ${
                m.tab === t ? 'bg-paper text-ink' : 'bg-fog text-mute hover:text-ink'
              }`}
            >
              <span className={`provider-word gauge ${m.tab === t ? 'gauge-on' : ''}`}>{PROVIDER_NAME[t]}</span>
            </button>
          ))}
        </div>

        <div className="sound-body min-h-0 flex-1 overflow-y-auto">
          {/* First and stably keyed: switching tabs must never remount the
              player that is making the sound. */}
          {m.embed && <EmbedPlayer key={m.embed.embedUrl} link={m.embed} onStop={m.stopEmbed} />}
          {np && <NowPlayingRow />}
          {m.tab === 'spotify' ? <SpotifyAccount /> : <AppleAccount />}
          <HouseMix provider={m.tab} />
          <PasteLink />
          <Recent />
          <DevHint />
        </div>
      </section>

      <div className={`pointer-events-auto flex items-stretch divide-x divide-white/25 border-t border-white/25 bg-ink ${immersive ? 'flex-row-reverse border-r' : 'border-l'}`}>
        {transport}
        <button
          ref={pillRef}
          onClick={() => m.setOpen(!m.open)}
          aria-expanded={m.open}
          aria-controls="sound-panel"
          className={`dock-main relative flex items-center ${DOCK_CELL} ${playingText ? 'max-w-[min(60vw,20rem)] grid-flow-col gap-2.5 px-3.5' : ''}`}
        >
          <SoundBars active={playing} />
          {playingText ? (
            <span className="truncate text-[0.9rem] font-semibold"><span className="sr-only">Sound, </span>{playingText}</span>
          ) : (
            <span
              className={`dock-name absolute top-0 grid h-full place-items-center bg-ink px-3.5 text-[0.95rem] font-bold ${
                immersive ? 'is-left left-full' : 'right-full'
              }`}
            >
              Sound
            </span>
          )}
        </button>
      </div>
    </div>
  )
}

/** Three hairline bars; they move only while something is playing. */
function SoundBars({ active }: { active: boolean }) {
  return (
    <span aria-hidden className={`sound-bars ${active ? 'is-playing' : ''}`}>
      <i />
      <i />
      <i />
    </span>
  )
}

// ── panel sections ───────────────────────────────────────────────────────────

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <p className="text-[1rem] font-bold leading-snug">{children}</p>
}

function Note({ children }: { children: React.ReactNode }) {
  return <p className="text-[0.9rem] leading-snug text-mute">{children}</p>
}

function EmbedPlayer({ link, onStop }: { link: MusicLink; onStop: () => void }) {
  const spotify = link.provider === 'spotify'
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-3">
        <SectionLabel>Playing a {linkLabel(link)}</SectionLabel>
        <button onClick={onStop} className={textButton}>
          Stop
        </button>
      </div>
      <iframe
        title={`${PROVIDER_NAME[link.provider]} player`}
        src={link.embedUrl}
        height={embedHeight(link)}
        className="w-full border-0 bg-fog"
        // Permission and sandbox values from each provider's own embed snippet.
        allow={
          spotify
            ? 'autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture'
            : 'autoplay *; encrypted-media *; fullscreen *; clipboard-write'
        }
        sandbox={
          spotify
            ? undefined
            : 'allow-forms allow-popups allow-same-origin allow-scripts allow-storage-access-by-user-activation allow-top-navigation-by-user-activation'
        }
      />
      <div className="mt-2 flex items-start justify-between gap-4">
        <Note>Playing in {PROVIDER_NAME[link.provider]}’s own player. What you hear depends on your account there.</Note>
        <a href={link.openUrl} target="_blank" rel="noopener noreferrer" className={`${textButton} shrink-0`}>
          Open
          <span className="sr-only"> in {PROVIDER_NAME[link.provider]}, new tab</span>
        </a>
      </div>
    </div>
  )
}

function NowPlayingRow() {
  const { nowPlaying: np } = useMusic()
  if (!np) return null
  return (
    <div className="flex items-center gap-3.5">
      <Artwork src={np.image} />
      <div className="min-w-0">
        <p className="truncate text-[1.1rem] font-bold leading-tight">{np.title}</p>
        <p className="truncate text-[0.92rem] text-mute">{np.artist}, on {PROVIDER_NAME[np.provider]}</p>
      </div>
    </div>
  )
}

function Artwork({ src }: { src?: string }) {
  return src ? (
    <img src={src} alt="" className="h-12 w-12 shrink-0 bg-fog object-cover" loading="lazy" />
  ) : (
    <span aria-hidden className="h-12 w-12 shrink-0 bg-fog" />
  )
}

function PlaylistList<T extends PlaylistRow>({
  rows,
  onPick,
  empty,
}: {
  rows: T[]
  onPick: (row: T) => void
  empty: string
}) {
  if (!rows.length) return <Note>{empty}</Note>
  return (
    <ul className="-mx-4 border-t border-hair sm:-mx-5">
      {rows.map((row) => (
        <li key={row.id} className="border-b border-hair last:border-b-0">
          <button
            onClick={() => onPick(row)}
            className="gauge-host ring-in flex w-full items-center gap-3.5 px-4 py-2 text-left transition-colors duration-150 hover:bg-ink hover:text-paper sm:px-5"
          >
            <Artwork src={row.image} />
            <span className="truncate text-[1rem] font-semibold">{row.name}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function AccountBlock({
  provider,
  status,
  message,
  onConnect,
  onDisconnect,
  signedInWhenBroken,
  intro,
  children,
}: {
  provider: MusicProvider
  status: SessionStatus
  message: string | null
  onConnect: () => void
  onDisconnect: () => void
  /** Whether an `error` still leaves an account signed in (so offer sign-out). */
  signedInWhenBroken: boolean
  intro: string
  children?: React.ReactNode
}) {
  // Not configured on this store: offer nothing that cannot work.
  if (status === 'off') return null
  const name = PROVIDER_NAME[provider]
  return (
    <div className="flex flex-col gap-3">
      {status === 'signed-out' && (
        <>
          <p className={`text-[1.5rem] leading-[1] [font-stretch:84%] ${TITLE}`}>
            Play your own {name} while you browse
          </p>
          <button onClick={onConnect} className="btn-primary h-14 w-full !justify-start text-[1.05rem]">
            Connect {name}
          </button>
          <Note>{intro}</Note>
        </>
      )}
      {status === 'starting' && <SectionLabel>Connecting to {name}…</SectionLabel>}
      {(status === 'ready' || status === 'error') && (
        <>
          <div className="flex items-center justify-between gap-3">
            <SectionLabel>{status === 'ready' ? 'Your playlists' : `${name} is unavailable`}</SectionLabel>
            {(status === 'ready' || signedInWhenBroken) && (
              <button onClick={onDisconnect} className={textButton}>
                Disconnect
              </button>
            )}
          </div>
          {children}
        </>
      )}
      {message && (
        <p role="status" className="border-l-[6px] border-accent-deep pl-3 text-[0.95rem] leading-snug">
          {message}
        </p>
      )}
    </div>
  )
}

function SpotifyAccount() {
  const { spotify, playSpotify } = useMusic()
  return (
    <AccountBlock
      provider="spotify"
      status={spotify.status}
      message={spotify.message}
      onConnect={spotify.connect}
      onDisconnect={spotify.disconnect}
      signedInWhenBroken
      intro="Plays here with Spotify Premium. On a free account, paste a link below to use Spotify’s own player."
    >
      {spotify.status === 'ready' && (
        <PlaylistList
          rows={spotify.playlists}
          empty="No playlists on this account yet."
          onPick={(playlist) => playSpotify(playlist.uri)}
        />
      )}
    </AccountBlock>
  )
}

function AppleAccount() {
  const { apple, playApple } = useMusic()
  return (
    <AccountBlock
      provider="apple"
      status={apple.status}
      message={apple.message}
      onConnect={apple.connect}
      onDisconnect={apple.disconnect}
      signedInWhenBroken={false}
      intro="Plays here with an Apple Music subscription. Without one, paste a link below to use Apple’s own player."
    >
      {apple.status === 'ready' && (
        <>
          {apple.previewOnly && (
            <Note>This account has no Apple Music subscription, so tracks play as previews.</Note>
          )}
          <PlaylistList
            rows={apple.playlists}
            empty="No playlists in this library yet."
            onPick={(row) => playApple({ playlist: row.id })}
          />
        </>
      )}
    </AccountBlock>
  )
}

function HouseMix({ provider }: { provider: MusicProvider }) {
  const { playLink } = useMusic()
  const link = HOUSE_MIX[provider]
  if (!link || link.provider !== provider) return null
  return (
    <button
      onClick={() => playLink(link)}
      className="flex min-h-[3.25rem] w-full items-center justify-between gap-3 text-left transition-colors duration-150 hover:text-accent-deep"
    >
      <span className="text-[1rem] font-bold">Buddington house mix</span>
      <span className="font-jp text-[0.95rem] text-mute" lang="ja">バディントン</span>
    </button>
  )
}

function PasteLink() {
  const { tab, setTab, playLink } = useMusic()
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        const link = parseMusicLink(value)
        if (!link) {
          setError('That isn’t a Spotify or Apple Music link.')
          return
        }
        setError(null)
        setValue('')
        setTab(link.provider)
        playLink(link)
      }}
    >
      <label htmlFor="sound-link" className="block text-[1rem] font-bold leading-snug">
        Paste a playlist, album or track link
      </label>
      <div className="mt-3 flex border border-ink">
        <input
          id="sound-link"
          value={value}
          onChange={(e) => {
            setValue(e.target.value)
            if (error) setError(null)
          }}
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          placeholder={tab === 'spotify' ? 'open.spotify.com/playlist/…' : 'music.apple.com/…/playlist/…'}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? 'sound-link-error' : undefined}
          className="ring-in h-12 min-w-0 flex-1 bg-transparent px-3 text-[1rem] placeholder:text-mute"
        />
        <button
          type="submit"
          disabled={!value.trim()}
          className="bg-ink px-5 text-[1rem] font-bold text-paper transition-colors duration-150 hover:bg-accent-deep disabled:bg-fog disabled:text-mute"
        >
          Play
        </button>
      </div>
      {error && (
        <p id="sound-link-error" role="alert" className="mt-2 text-[0.95rem] font-semibold text-signal">
          {error}
        </p>
      )}
    </form>
  )
}

function Recent() {
  const { recent, embed, playLink } = useMusic()
  if (!recent || recent.embedUrl === embed?.embedUrl) return null
  return (
    <button onClick={() => playLink(recent)} className={`${textButton} text-left`}>
      Play the last {linkLabel(recent)} again
    </button>
  )
}

/** Owner-facing setup hint. Never shown in a production build. */
function DevHint() {
  const { tab, spotify, apple } = useMusic()
  if (!import.meta.env.DEV) return null
  const off = tab === 'spotify' ? spotify.status === 'off' : apple.status === 'off'
  if (!off) return null
  return (
    <p className="text-[0.85rem] leading-snug text-mute">
      Development note: {tab === 'spotify'
        ? 'connect is hidden, set VITE_SPOTIFY_CLIENT_ID (see .env.example).'
        : 'connect is hidden, run `netlify dev` with the APPLE_MUSIC_* variables (see .env.example).'}{' '}
      Pasted links work without either.
    </p>
  )
}
