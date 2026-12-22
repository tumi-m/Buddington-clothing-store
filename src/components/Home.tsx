// FILE: src/components/Home.tsx
// Home: "Stand still". Built with the scroll-craft procedure; the brief, the
// feeling curve and the score are in scrollcraft/builds/buddington-still/.
//
// Grammar: rhythmic cutlist. Twelve short sections, each painting its own
// ground and ending on a hard edge. Nothing is pinned, nothing has dwell, and
// no layer moves at a scroll-position rate (the grammar bans parallax).
//
// Signature move (useStillness): the hero and the peak are each three planes
// cut from the brand's own photographs: a clean crowd plate, a motion-streaked
// copy of it, and the man as a real alpha cutout. Scroll hard and the crowd
// smears and drifts while he stays sharp; stop and the street freezes. In the
// peak, holding still is what reveals the last line; in the Ghost section it is
// what hides the jacket.
// Sacred Red: none on this screen.

import { useCallback, useEffect, useRef, useState } from 'react'
import type { CSSProperties, ReactNode } from 'react'
import type { View } from '../types'
import { PRODUCTS, formatPrice, getProductById } from '../data/products'
import { useStillness } from '../hooks/useStillness'
import { useTilt } from '../hooks/useTilt'
import { Reveal } from './Motion'
import { SoundRow } from './MusicDock'
import '../home.css'

export interface HomeProps {
  onNavigate: (v: View) => void
  onOpenProduct: (id: string) => void
}

/** Section frame for one cut. `span` is its height in screens, less the bar. */
function Cut({
  span,
  className = '',
  children,
  label,
}: {
  span: number
  className?: string
  children?: ReactNode
  label?: string
}) {
  return (
    <section
      aria-label={label}
      className={`relative isolate overflow-hidden ${className}`}
      style={{ minHeight: `max(calc(${span} * (100svh - 4rem)), ${Math.round(span * 520)}px)` }}
    >
      {children}
    </section>
  )
}

/**
 * The three planes of a layered photograph, held back behind the complete
 * poster frame until every plane has decoded. The switch is instant, not a
 * crossfade: at rest the composite matches the poster pixel for pixel, but
 * mid-fade the half-transparent subject lets the rebuilt gap behind him show
 * through as a ghost.
 */
function FilmScene({
  name,
  subjectAlt,
  objectPosition,
  onReady,
  children,
}: {
  name: 'street' | 'crowd'
  subjectAlt: string
  objectPosition: string
  /** Fires once, when every plane has decoded and the scene has switched in. */
  onReady?: () => void
  /** Rendered between the crowd and the subject, so it passes behind him. */
  children?: ReactNode
}) {
  const [loaded, setLoaded] = useState(0)
  const refs = useRef<(HTMLImageElement | null)[]>([])
  // Images already in the cache can finish before React attaches onLoad.
  useEffect(() => {
    setLoaded(refs.current.filter(img => img?.complete && img.naturalWidth > 0).length)
  }, [])
  const onLoad = () => setLoaded(n => n + 1)
  const ready = loaded >= 3
  const pos: CSSProperties = { objectPosition }
  const readyFired = useRef(false)
  useEffect(() => {
    if (ready && !readyFired.current) {
      readyFired.current = true
      onReady?.()
    }
  }, [ready, onReady])

  return (
    <>
      <img
        src={`/film/${name}-poster.webp`}
        alt=""
        aria-hidden="true"
        className="film-plane"
        style={pos}
        // React 18 only passes this attribute through in lower case.
        {...{ fetchpriority: name === 'street' ? 'high' : 'auto' }}
        loading={name === 'street' ? 'eager' : 'lazy'}
        decoding="async"
      />
      <div
        className={`absolute inset-0 ${ready ? 'opacity-100' : 'opacity-0'}`}
        aria-hidden={!ready}
      >
        <img
          ref={el => { refs.current[0] = el }}
          src={`/film/${name}-plate.webp`}
          alt=""
          className="film-plane film-plate"
          style={pos}
          onLoad={onLoad}
          decoding="async"
        />
        <img
          ref={el => { refs.current[1] = el }}
          src={`/film/${name}-streak.webp`}
          alt=""
          className="film-plane film-streak"
          style={pos}
          onLoad={onLoad}
          decoding="async"
        />
      </div>
      {children}
      <img
        ref={el => { refs.current[2] = el }}
        src={`/film/${name}-subject.webp`}
        alt={subjectAlt}
        className={`film-plane z-[2] ${ready ? 'opacity-100' : 'opacity-0'}`}
        style={pos}
        onLoad={onLoad}
        decoding="async"
      />
    </>
  )
}

/** The three cloths the copy names, and the piece each is cut for. */
const CLOTHS = [
  { id: 'obsidian-coat', cloth: 'Wool melton', piece: 'Obsidian Coat', at: '50% 50%' },
  { id: 'monolith-knit', cloth: 'Heavy merino', piece: 'Monolith Knit', at: '50% 100%' },
  { id: 'verge-overshirt', cloth: 'Waxed cotton', piece: 'Verge Overshirt', at: '62% 50%' },
] as const

/** Beside a garment somebody is wearing in a photograph: it has no page to open. */
function CampaignNote({ className = '' }: { className?: string }) {
  return (
    <p className={`text-[0.88rem] leading-snug text-white/90 max-[359px]:text-[0.84rem] max-[359px]:[font-stretch:84%] md:text-[0.95rem] ${className}`}>
      <span className="whitespace-nowrap">Campaign piece.</span>{' '}
      <span className="whitespace-nowrap">Not for sale.</span>
    </p>
  )
}

/** A few seconds recorded from the experience. Plays only while on screen, and
 *  not at all under reduced motion, where the poster frame stands in for it. */
function GaleFilm() {
  const ref = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    const v = ref.current
    if (!v || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) void v.play().catch(() => undefined)
      else v.pause()
    }, { rootMargin: '15% 0px' })
    io.observe(v)
    return () => io.disconnect()
  }, [])
  return (
    <video ref={ref} className="film-plane gale-film" muted loop playsInline preload="none" poster="/film/gale-poster.webp" aria-hidden="true" tabIndex={-1}>
      <source src="/film/gale-small.mp4" type="video/mp4" media="(max-width: 900px)" />
      <source src="/film/gale.mp4" type="video/mp4" />
    </video>
  )
}

export function Home({ onNavigate, onOpenProduct }: HomeProps) {
  const rootRef = useRef<HTMLDivElement>(null)
  const peakRef = useRef<HTMLDivElement>(null)
  const tilt = useTilt(7)
  useStillness(rootRef, peakRef)
  // The page opens mid-rush once the hero's planes are on screen, so the
  // mechanic teaches itself without a "scroll" cue.
  const startRush = useCallback(() => {
    rootRef.current?.dispatchEvent(new Event('film:rush'))
  }, [])

  return (
    <div ref={rootRef} className="film">
      {/* ── 1 · Pulse ─────────────────────────────────────────────────────
          The street smears past a man who does not move, and the headline stands
          in the street behind him. On a wide screen it parts around his shoulders;
          on a tall one it is stacked, and his head is in front of the foot of it. */}
      <section
        aria-label="Stand still"
        className="hero relative isolate overflow-hidden bg-dark-bg text-paper"
      >
        <div className="hero-film">
          <FilmScene
            name="street"
            objectPosition="50% 42%"
            onReady={startRush}
            subjectAlt="A man in a white Buddington tee stands still on a night street while traffic streaks past him."
          >
            {/* A band of density only where the two words sit, stacked under the
                subject so he keeps the photograph's full brightness. The right of
                the frame is headlights; without this "still." loses its edges. */}
            <div
              aria-hidden="true"
              className="pointer-events-none hero-wide absolute inset-x-0 z-[1]"
              style={{
                top: '34%',
                height: '36%',
                background:
                  'linear-gradient(180deg, rgba(11,13,18,0) 0%, rgba(11,13,18,0.62) 30%, rgba(11,13,18,0.62) 70%, rgba(11,13,18,0) 100%)',
              }}
            />
            <h1
              className="hero-wide film-display absolute inset-x-0 z-[1] uppercase"
              style={{
                top: '44%',
                // The first word ends at 41vw and is 3.85em long, and has to start clear of a cutout.
                fontSize: 'clamp(4rem, min(9.6vw, (41vw - var(--cut-l)) / 3.9), 10rem)',
                textShadow: '0 3px 28px rgba(11,13,18,0.45)',
              }}
            >
              <span className="absolute right-[59vw] whitespace-nowrap">Stand</span>{' '}
              <span className="absolute left-[60.5vw] whitespace-nowrap">still.</span>
              {/* Reserve the line box the absolutely placed words left behind. */}
              <span aria-hidden="true" className="invisible">Stand</span>
            </h1>
            {/* Tall: two lines, each as wide as the screen allows, hung off the top
                of his head. The same density under them, and none over him. */}
            <div aria-hidden="true" className="hero-shade hero-tall pointer-events-none z-[1]" />
            <p aria-hidden="true" className="hero-stack hero-tall film-display z-[1] uppercase">
              <span>Stand</span><span>still.</span>
            </p>
          </FilmScene>
        </div>

        <div className="hero-wide film-scrim-lead pointer-events-none absolute inset-0 z-[3]" />
        <div className="hero-wide film-scrim-trail pointer-events-none absolute inset-0 z-[3]" />
        <div className="hero-foot hero-tall pointer-events-none z-[3]" />

        {/* On a tall screen the copy sits below his chest, clear of the tee's wordmark. */}
        <div className="gutter absolute inset-x-0 bottom-0 z-[4] grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-5 pb-6 md:items-end md:gap-y-6 md:pb-12">
          <h1 className="hero-tall sr-only">Stand still.</h1>
          <p className="col-span-2 max-w-[26rem] text-balance text-[1.02rem] leading-relaxed text-paper/85 md:max-w-[min(24rem,28vw)]">
            Clothes for the one person on the street who isn't in a hurry.
          </p>
          <button
            onClick={() => onNavigate('shop')}
            className="btn-on-dark"
          >
            Shop the collection
          </button>
          <CampaignNote className="hero-note md:justify-self-end md:text-right" />
        </div>
      </section>

      {/* ── 2 · Impatience ─────────────────────────────────────────────────
          The line is in a hurry too: scroll and it is squeezed, stop and it
          opens to its full width. Broken by hand so the squeeze never re-wraps. */}
      <Cut span={0.86} label="Everyone is late for something" className="flex items-center bg-paper text-ink">
        <h2 className="rush-type film-display gutter w-full py-16 uppercase" aria-label="Everyone is late for something.">
          <span aria-hidden="true">Everyone is</span>
          <span aria-hidden="true">late for</span>
          <span aria-hidden="true">something.</span>
        </h2>
      </Cut>

      {/* ── 3 · Curiosity ──────────────────────────────────────────────────
          The cloth goes first: three of them edge to edge, each one a way into the
          piece it is cut for, with its price. The line under them only names what
          they have just done. */}
      <Cut span={1} label="Let the cloth talk" className="flex flex-col bg-paper text-ink">
        <div className="gutter order-2 pb-10 pt-9 md:pb-9 md:pt-8">
          <h2 className="cloth-type film-display film-tall uppercase" aria-label="Let the cloth talk.">
            <Reveal as="span" variant="up" innerClassName="cloth-line">
              <span>Let the </span><span>cloth </span><span>talk.</span>
            </Reveal>
          </h2>
          <p className="mt-5 max-w-[30rem] text-balance text-[1.05rem] leading-relaxed text-mute md:mt-6">
            <span className="inline-block">One dense, one knitted, one waxed.</span>{' '}
            <span className="inline-block">All cut on the Cape Town to Tokyo axis.</span>
          </p>
        </div>
        <div className="safe-x order-1 grid min-h-[36svh] flex-1 grid-cols-3 md:min-h-[44svh] bg-ink">
          {CLOTHS.map((c, i) => {
            const piece = getProductById(c.id)
            const price = piece ? formatPrice(piece) : ''
            return (
              <button
                key={c.id}
                onClick={() => onOpenProduct(c.id)}
                aria-label={`${c.cloth}. See the ${c.piece}, ${price}`}
                className="gauge-host ring-in cloth group relative overflow-hidden text-left text-white"
              >
                <Reveal variant="wipe" delay={i * 90} className="absolute inset-0" innerClassName="absolute inset-0">
                  <img src={`/renders/${c.id}-detail.webp`} alt="" loading="lazy" decoding="async" className={`w-full object-cover ${c.id === 'monolith-knit' ? 'absolute bottom-0 h-[128%]' : 'h-full'}`} style={{ objectPosition: c.at }} />
                </Reveal>
                <span className="cloth-cap">
                  <span className="gauge cloth-name">{c.cloth}</span>
                  <span className="cloth-piece">{c.piece}</span>
                  <span className="cloth-price">
                    {price}
                    <span aria-hidden="true" className="inline-block transition-transform duration-200 group-hover:translate-x-[0.25em] motion-reduce:transition-none">→</span>
                  </span>
                </span>
              </button>
            )
          })}
        </div>
      </Cut>

      {/* ── 4 · Amusement ──────────────────────────────────────────────── */}
      <Cut span={0.95} label="We are not that serious" className="grid items-center bg-accent-deep text-white md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <div className="gutter z-[1] pt-16 md:py-16 md:pr-0">
          <Reveal as="h2" variant="up" className="film-display whitespace-nowrap uppercase" style={{ fontSize: 'clamp(3rem, 7.2vw, 8rem)' }}>
            We're<br />not that<br />serious.
          </Reveal>
          <Reveal as="p" variant="up" delay={70} className="mt-6 text-[1.05rem] text-white/90">
            Los Buddington Hermanos. <span className="whitespace-nowrap">Yes, really.</span>
          </Reveal>
          <CampaignNote className="mt-3" />
        </div>
        <div className="flex justify-center px-2 pb-6 pt-6 md:px-0 md:pb-0 md:pt-0">
          <div ref={tilt} className="tilt w-[min(94vw,46rem)] md:w-[min(54vw,94svh)]">
            <img
              src="/film/hermanos-cut.webp"
              alt="A light blue tee printed with two cartoon chickens and the words Los Buddington Hermanos."
              loading="lazy"
              decoding="async"
              className="h-auto w-full"
              width={1011}
              height={961}
            />
          </div>
        </div>
      </Cut>

      {/* ── 5 · Stillness · PEAK ───────────────────────────────────────────
          The largest span on the page. The last line only appears once the
          visitor has stopped scrolling with the crowd on screen. */}
      <div ref={peakRef} data-still="0">
        <Cut span={1.4} label="Everyone kept walking" className="peak bg-dark-bg text-paper">
          <div className="peak-film">
            <FilmScene
              name="crowd"
              objectPosition="50% 0%"
              subjectAlt="The same man in a white hoodie with the iridescent wordmark, still, while a crowd walks at him."
            />
            <div className="peak-scrim pointer-events-none absolute z-[1]" />
          </div>
          {/* Stops short of the hoodie's wordmark: that is the product, and a
              band scrim across it would sell a dimmer garment than the photo. The
              last line brings its own, no taller than itself. */}
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-[3] h-[26%] bg-gradient-to-t from-dark-bg/90 via-dark-bg/60 to-transparent" />

          {/* Beside his head on a wide screen, above it on a tall one. Broken by
              hand, so it can never run across his face. */}
          <h2 className="peak-line film-display absolute left-0 top-0 z-[4] uppercase" aria-label="Everyone kept walking.">
            <span>Everyone </span><span>kept </span><span>walking.</span>
          </h2>
          <p
            className="film-display film-resolve absolute inset-x-0 bottom-0 gutter z-[4] pb-14 uppercase text-accent-light md:pb-12"
            // Two lines at every width: below 420px the second is the full measure.
            style={{ fontSize: 'max(min(7.55vw, 2rem), min(5.4vw, 5.2rem, 8.4svh))' }}
          >
            You stopped.<br />So did the street.
          </p>
          <CampaignNote className="gutter absolute bottom-0 right-0 z-[4] pb-5 max-md:left-0 md:pb-12" />
        </Cut>
      </div>

      {/* ── 6 · Warmth ─────────────────────────────────────────────────────
          One city on each side, and the bag between them. The photograph is the
          whole section; its backdrop runs on upwards to make room for the line. */}
      <section aria-label="Cape Town to Tokyo, hand to hand" className="handoff relative isolate overflow-hidden text-ink">
        <img
          src="/film/campaign-handoff.webp"
          alt="A Buddington bag passed from a hand in a wax-print sleeve to a hand in a black leather glove."
          loading="lazy"
          decoding="async"
          width={1294}
          height={1082}
          className="handoff-plate"
        />
        <h2 className="handoff-line film-display gutter relative flex flex-wrap justify-between uppercase sm:flex-nowrap">
          <Reveal as="span" variant="up">Cape Town</Reveal>{' '}
          <Reveal as="span" variant="up" delay={110} className="ml-auto">to Tokyo</Reveal>
        </h2>
      </section>

      {/* ── 7 · Desire ─────────────────────────────────────────────────────
          The mark he wore, the mark on the bag, and now the mark alone, in its
          two materials: fleece and glass. Each is shown whole, or it is noise, and
          the glass is centred by its letters, not by the edges of its file. */}
      <section aria-label="The weight of silence" className="grid overflow-hidden bg-[#01040d] text-paper md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <Reveal variant="wipe">
          <img
            src="/film/campaign-folds.webp"
            alt="BUDDINGTON in tall letters, cut into a photograph of folded white hoodies."
            loading="lazy"
            decoding="async"
            width={1436}
            height={1738}
            className="h-auto w-full"
          />
        </Reveal>
        <div className="relative grid content-center py-16 md:py-0">
          <Reveal variant="wipe" delay={120}>
            <img
              src="/film/campaign-wordmark.webp"
              alt="The Buddington wordmark in iridescent glass, arched across a black ground."
              loading="lazy"
              decoding="async"
              width={1500}
              height={705}
              className="glass-mark h-auto w-full"
            />
          </Reveal>
          <Reveal
            as="p"
            variant="up"
            delay={260}
            className="absolute bottom-6 left-5 z-[1] text-[1.05rem] text-paper/80 sm:left-8 lg:left-10"
          >
            A/W 41. The weight of silence.
          </Reveal>
        </div>
      </section>

      {/* ── 8 · Appetite ───────────────────────────────────────────────────
          The collection on one rail, every piece at the same scale. The one
          you reach for gets the room. */}
      <Cut span={1} label="Six pieces" className="flex flex-col bg-fog text-ink">
        <div className="gutter flex items-end justify-between gap-6 pt-14">
          <Reveal as="h2" variant="up" className="film-display uppercase" style={{ fontSize: 'clamp(3rem, 7.4vw, 8rem)' }}>
            Six pieces.
          </Reveal>
          <button onClick={() => onNavigate('shop')} className="btn-secondary mb-2 hidden shrink-0 sm:inline-flex">See the collection</button>
        </div>
        <ul className="lineup no-scrollbar mt-6 flex-1">
          {PRODUCTS.map(p => (
            <li key={p.id} className="gauge-host lineup-piece">
              <button onClick={() => onOpenProduct(p.id)} aria-label={`${p.name}, ${p.colorway}, ${formatPrice(p)}`} className="ring-in">
                <img src={p.renders.front} alt="" loading="lazy" decoding="async" width={1440} height={1800} />
                <span className="lineup-cap">
                  <span className="gauge">{p.name}</span>
                  <span className="tabular-nums">{formatPrice(p)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Cut>

      {/* ── 9 · Play ──────────────────────────────────────────────────────
          Not an illustration of the experience: a frame out of it. */}
      <Cut span={1} label="Put it in a gale" className="flex flex-col justify-between bg-ink text-white">
        <GaleFilm />
        <h2 className="film-display gutter relative z-[1] pt-14 uppercase text-ink max-[359px]:pt-7" style={{ fontSize: 'clamp(2.35rem, max(7.4vw, min(11.4vw, 2.7rem)), 8rem)' }}>
          Put it in a gale<br />before you buy it.
        </h2>
        <div className="relative z-[1] flex max-w-[34rem] flex-col items-start gap-5 bg-ink px-5 py-6 sm:ml-[max(var(--gutter),var(--cut-l))] sm:px-6">
          <p className="text-balance text-[1.05rem] leading-relaxed text-white/90">
            Stand any piece in a field below Table Mountain, then set the weather yourself: sun,
            wind, rain, snow or hail.
          </p>
          <button onClick={() => onNavigate('experience')} className="btn-on-dark">Open the experience</button>
        </div>
      </Cut>

      {/* ── 10 · Intrigue ──────────────────────────────────────────────────
          The jacket is already here. It carries the same print as the wall, in
          register, so while the page is still there is nothing to see. */}
      <Cut span={1} label="Ghost" className="flex items-end bg-ink text-white">
        <div className="hide-wall" aria-hidden="true" />
        <div className="hide-jacket" aria-hidden="true"><div /></div>
        <div className="gutter relative z-[1] max-w-[44rem] bg-ink pb-8 pt-7">
          <h2 className="film-display film-tall uppercase" style={{ fontSize: 'clamp(3.2rem, 8vw, 8.6rem)' }}>
            There is a jacket in this picture.
          </h2>
          <p className="mt-4 max-w-[34rem] text-pretty text-[1.05rem] leading-relaxed text-white/85">
            It only shows when the page moves. Ghost is an anti-computer-vision capsule: three
            pieces in dazzle, a print that breaks up the outline of whoever is inside it.
          </p>
          <button onClick={() => onNavigate('ghost')} className="btn-on-dark mt-6">See the Ghost capsule</button>
        </div>
      </Cut>

      {/* ── 11 · Decision ──────────────────────────────────────────────────
          The last cut is the action, at full bleed, and it holds. No footer
          after it: an ending that turns into a footer is not an ending. The
          small print and, on phones, the sound control sit on its own ground. */}
      <Cut span={1} label="Shop the collection" className="flex flex-col justify-between bg-accent-deep text-white">
        <div className="gutter pb-16 pt-16 md:pt-20">
          <div className="final-type">
            <button
              onClick={() => onNavigate('shop')}
              aria-label="Shop the collection"
              className="film-display group block text-left uppercase leading-[0.86] transition-transform duration-150 active:scale-[0.99]"
            >
              Shop the<br />
              <span className="whitespace-nowrap">
                collection{' '}
                <span aria-hidden="true" className="inline-block transition-transform duration-200 group-hover:translate-x-[0.12em]">→</span>
              </span>
            </button>
          </div>
        </div>
        <div>
          <div className="gutter grid gap-x-10 gap-y-2 pb-7 text-[0.95rem] leading-relaxed text-white lg:grid-cols-[1fr_auto] lg:items-end lg:pb-8">
            <p className="max-w-[46rem] text-balance">
              The six pieces are digital samples, rendered from their own sewing patterns.
            </p>
            <p className="flex flex-wrap gap-x-6 gap-y-1">
              <span>Est. Cape Town MCMLXXXIV</span>
              <span className="whitespace-nowrap">A/W 41. <span className="ml-1 font-jp" lang="ja">バディントン</span></span>
            </p>
          </div>
          <SoundRow />
        </div>
      </Cut>
    </div>
  )
}
