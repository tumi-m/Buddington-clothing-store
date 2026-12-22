// FILE: src/App.tsx
// Single-page view-state shell (no router: AGENTS.md). The editorial screens
// share one scroll container; the experience is a full-screen view beside them.
// Which view is showing comes from the browser's own history (useEntry), so the
// phone's Back button works; nothing is put in the URL.

import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Nav } from './components/Nav'
import { Home } from './components/Home'
import { Shop } from './components/Shop'
import { ProductDetail } from './components/ProductDetail'
import { GhostCapsule } from './components/GhostCapsule'
import { CartDrawer } from './components/CartDrawer'
import { AddedToast } from './components/AddedToast'
import { FieldGate, FieldLoading, refetchStyles } from './components/FieldGate'
import { amend, currentEntry, goTo, leave, useEntry } from './hooks/useEntry'
import { useScrollChrome } from './hooks/useScrollChrome'
import { useMusicDockPlacement } from './music/MusicContext'
import { getProductById } from './data/products'
import type { View } from './types'

// The field carries the whole 3D stack, so it is fetched only when asked for.
const loadField = () => import('./components/Experience')

/** Read out when a page takes focus, and shown on the browser's tab. */
const NAME: Record<Exclude<View, 'product'>, string> = {
  home: 'Home',
  shop: 'Collection',
  ghost: 'Ghost',
  experience: 'Experience',
}

const openProduct = (id: string) => {
  const at = currentEntry()
  goTo({
    view: 'product',
    productId: id,
    // From one piece to the next, "back" still means the collection.
    base: at.view === 'shop' ? at.depth : at.view === 'product' ? at.base : undefined,
  })
}

const enterExperience = (garment = currentEntry().garment) =>
  goTo({ view: 'experience', garment, base: currentEntry().depth })

// Back to where they came in from, exactly as they left it.
const exitExperience = () => leave({ view: 'home' })

// From a piece this is a step back, so the filter and the place are kept. From
// anywhere else the collection starts at the top with everything in it.
const backToCollection = () => leave({ view: 'shop', filter: 'ALL' })

export default function App() {
  const view = useEntry(e => e.view)
  const productId = useEntry(e => e.productId)
  const garment = useEntry(e => e.garment)
  const filter = useEntry(e => e.filter)
  // The page under the bag. Opening the bag is a step in the history, not a new page.
  const page = useEntry(e => (e.bag ? e.base ?? e.depth : e.depth))
  const product = view === 'product' && productId ? getProductById(productId) : undefined
  const name = view === 'product' ? product?.name ?? 'Missing piece' : NAME[view]

  // The editorial shell is its own scroll container (the document never
  // scrolls), so view changes set this element rather than the window.
  const scrollerRef = useRef<HTMLDivElement>(null)
  const viewRef = useRef<HTMLElement | null>(null)

  // A new page starts at the top; one gone back to starts where it was left.
  useLayoutEffect(() => {
    const el = scrollerRef.current
    const { scroll } = currentEntry()
    el?.scrollTo({ top: scroll })
    if (!el || !scroll) return
    // After a reload the page is first set in a stand-in font and can be a line or
    // two longer. The browser would shift the page to make up for each one, and the
    // place would creep upwards with every reload. So it is held until the type is
    // in, then set again, unless the visitor has scrolled by then.
    const landed = el.scrollTop
    let live = true
    el.style.setProperty('overflow-anchor', 'none')
    const release = () => el.style.removeProperty('overflow-anchor')
    document.fonts.ready.then(() => {
      if (!live) return
      if (el.scrollTop === landed) el.scrollTo({ top: scroll })
      release()
    })
    return () => { live = false; release() }
  }, [page])

  // The control that was pressed usually leaves with its page. Focus goes to the
  // new one, which also has it read out. Never on arrival: nobody asked for it.
  const focused = useRef(page)
  useEffect(() => {
    document.title = view === 'home' ? 'Buddington. A/W 41 Collection' : `${name}. Buddington`
    if (focused.current === page) return
    focused.current = page
    viewRef.current?.focus({ preventScroll: true })
  }, [page, view, name])

  // Publishes scroll progress + a scrolled flag onto the container for the
  // progress rail and the condensing nav to read in CSS.
  useScrollChrome(scrollerRef, page)

  // Keep the sound dock clear of each view's own controls and text.
  useMusicDockPlacement(view === 'experience' ? 'immersive' : 'editorial')

  const navigate = useCallback((v: View) => {
    const at = currentEntry().view
    if (v === at) scrollerRef.current?.scrollTo({ top: 0 })
    else if (v === 'experience') enterExperience()
    else if (v === 'shop' && at === 'product') backToCollection()
    else goTo({ view: v, filter: 'ALL' })
  }, [])

  // A lazy component that failed stays failed, so each failure gets a fresh one.
  const [Experience, setExperience] = useState(() => lazy(loadField))
  const renewField = useCallback(() => {
    setExperience(() => lazy(() => refetchStyles().then(loadField)))
  }, [])

  return (
    <>
      {view === 'experience' ? (
        <div
          ref={el => { viewRef.current = el }}
          tabIndex={-1}
          role="group"
          aria-label={name}
          className="absolute inset-0"
        >
          <FieldGate
            onNavigate={navigate}
            onBack={exitExperience}
            onRetry={() => viewRef.current?.focus({ preventScroll: true })}
            onFail={renewField}
          >
            <Suspense fallback={<FieldLoading onNavigate={navigate} />}>
              <Experience
                garment={garment}
                onGarmentChange={id => amend({ garment: id })}
                onNavigate={navigate}
                onExit={exitExperience}
              />
            </Suspense>
          </FieldGate>
        </div>
      ) : (
        // ── Editorial shell (scrollable, house grammar) ─────────────────────
        <div ref={scrollerRef} data-scroller className="absolute inset-0 overflow-y-auto bg-paper text-ink">
          {/* Keyboard users can jump the nav straight to the page content. */}
          <a
            href="#main"
            onClick={e => {
              // Followed as a link it would add a hash to the URL and an entry to Back.
              e.preventDefault()
              viewRef.current?.focus()
            }}
            className="sr-only-focusable btn-primary absolute left-4 top-4 z-50"
          >
            Skip to content
          </a>
          <Nav view={view} onNavigate={navigate} tone={view === 'home' ? 'loud' : 'default'} />
          {/* `key` restarts the entrance animation on every view change, and gives
              each piece a page of its own: no size carried over from the last. */}
          <main
            id="main"
            key={product?.id ?? view}
            ref={el => { viewRef.current = el }}
            tabIndex={-1}
            aria-label={name}
            className="view-enter"
          >
            {view === 'home' && <Home onNavigate={navigate} onOpenProduct={openProduct} />}
            {view === 'shop' && (
              <Shop
                filter={filter}
                onFilter={f => amend({ filter: f })}
                onOpenProduct={openProduct}
                onNavigate={navigate}
                onViewInElements={enterExperience}
              />
            )}
            {view === 'product' && product && (
              <ProductDetail
                product={product}
                onBack={backToCollection}
                onViewInElements={enterExperience}
                onOpenProduct={openProduct}
              />
            )}
            {view === 'product' && !product && <MissingProduct onBack={backToCollection} />}
            {view === 'ghost' && <GhostCapsule onViewInElements={enterExperience} />}
          </main>
        </div>
      )}

      {/* Beside the views, not inside them: what has been typed at the checkout
          outlives a look at another page. */}
      <CartDrawer />
      <AddedToast />
    </>
  )
}

function MissingProduct({ onBack }: { onBack: () => void }) {
  return (
    <section className="gutter flex min-h-[calc(100svh-4rem)] flex-col justify-between gap-10 bg-fog pb-[min(2.5rem,6svh)] pt-[min(3rem,6svh)]">
      <h1 className="film-display text-[min(clamp(3rem,13vw,12rem),22svh)] uppercase">
        That piece<br />is gone.
      </h1>
      <div>
        <p className="mb-6 max-w-[34rem] text-[1.05rem] leading-relaxed">The rest of the collection is still here.</p>
        <button onClick={onBack} className="btn-primary">Back to the collection</button>
      </div>
    </section>
  )
}
