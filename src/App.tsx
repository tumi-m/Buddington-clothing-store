// FILE: src/App.tsx
// Single-page view-state shell (no router: AGENTS.md). The editorial screens
// share one scroll container; the experience is a full-screen view beside them.

import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Nav } from './components/Nav'
import { Home } from './components/Home'
import { Shop } from './components/Shop'
import { ProductDetail } from './components/ProductDetail'
import { GhostCapsule } from './components/GhostCapsule'
import { CartDrawer } from './components/CartDrawer'
import { AddedToast } from './components/AddedToast'
import { useScrollChrome } from './hooks/useScrollChrome'
import { useMusicDockPlacement } from './music/MusicContext'
import { getProductById } from './data/products'
import { GARMENTS } from './data/garments'
import type { View } from './types'

// The field carries the whole 3D stack, so it is fetched only when asked for.
const Experience = lazy(() => import('./components/Experience'))

export default function App() {
  const [view, setView] = useState<View>('home')
  const [productId, setProductId] = useState<string | null>(null)
  const [returnView, setReturnView] = useState<View>('home')
  const [selectedGarment, setSelectedGarment] = useState<string>(GARMENTS[0].id)

  // The editorial shell is its own scroll container (the document never
  // scrolls), so view changes reset this element rather than the window.
  const scrollerRef = useRef<HTMLDivElement>(null)
  const resetScroll = useCallback(() => {
    scrollerRef.current?.scrollTo({ top: 0 })
  }, [])

  // Publishes scroll progress + a scrolled flag onto the container for the
  // progress rail and the condensing nav to read in CSS.
  useScrollChrome(scrollerRef)

  // Keep the sound dock clear of each view's own controls and text.
  useMusicDockPlacement(view === 'experience' ? 'immersive' : 'editorial')

  const navigate = useCallback((v: View) => {
    if (view !== 'experience') setReturnView(view)
    setView(v)
    // Reset scroll on view change. The editorial shell scrolls inside its own
    // container, not the document, so window.scrollTo would do nothing here.
    if (v !== 'experience') resetScroll()
  }, [view])

  const openProduct = useCallback((id: string) => {
    setProductId(id)
    setView('product')
    resetScroll()
  }, [])

  const enterExperience = useCallback((garmentId?: string) => {
    const target = garmentId ?? selectedGarment
    setSelectedGarment(target)
    setView('experience')
  }, [selectedGarment])

  const exitExperience = useCallback(() => {
    setView(returnView)
  }, [returnView])

  if (view === 'experience') {
    return (
      <>
        <Suspense fallback={<div className="absolute inset-0 bg-ink" role="status" aria-label="Loading the experience" />}>
          <Experience
            garment={selectedGarment}
            onGarmentChange={setSelectedGarment}
            onNavigate={navigate}
            onExit={exitExperience}
          />
        </Suspense>
        <CartDrawer />
        <AddedToast />
      </>
    )
  }

  // ── Editorial shell (scrollable, house grammar) ───────────────────────────
  const product = productId ? getProductById(productId) : undefined

  return (
    <div ref={scrollerRef} data-scroller className="absolute inset-0 overflow-y-auto bg-paper text-ink">
      {/* Keyboard users can jump the nav straight to the page content. */}
      <a
        href="#main"
        className="sr-only-focusable btn-primary absolute left-4 top-4 z-50"
      >
        Skip to content
      </a>
      <Nav view={view} onNavigate={navigate} tone={view === 'home' ? 'loud' : 'default'} />
      {/* `key` restarts the entrance animation on every view change. */}
      <main id="main" key={view} className="view-enter">
        {view === 'home' && <Home onNavigate={navigate} onOpenProduct={openProduct} />}
        {view === 'shop' && <Shop onOpenProduct={openProduct} onNavigate={navigate} onViewInElements={enterExperience} />}
        {view === 'product' && product && (
          <ProductDetail
            product={product}
            onBack={() => navigate('shop')}
            onViewInElements={enterExperience}
            onOpenProduct={openProduct}
          />
        )}
        {view === 'product' && !product && (
          <MissingProduct onBack={() => navigate('shop')} />
        )}
        {view === 'ghost' && <GhostCapsule />}
      </main>

      <CartDrawer />
      <AddedToast />
    </div>
  )
}

function MissingProduct({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-[1200px] px-4 py-24 text-center sm:px-6 lg:px-8">
      <p className="mt-5 text-[1.5rem] font-medium text-ink">
        That piece is no longer in the collection.
      </p>
      <button onClick={onBack} className="btn-primary mt-7">
        Back to the collection
      </button>
    </div>
  )
}