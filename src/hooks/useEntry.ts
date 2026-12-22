// FILE: src/hooks/useEntry.ts
// Where the visitor is, kept in the browser's own history. No router, and
// nothing in the URL: every step is one history entry whose state says what it
// shows, so the phone's Back button undoes the last step instead of leaving.
//
// The current entry is the single source of truth. App reads the view from it,
// the bag reads its stage from it, and nothing keeps a second copy to fall out
// of step. Stepping back always goes through the browser, so closing the bag by
// its own button leaves no stray entry behind to swallow a later Back.

import { useSyncExternalStore } from 'react'
import { GARMENTS, getGarmentById } from '../data/garments'
import type { ShopFilter } from '../data/products'
import type { View } from '../types'

export type BagStage = 'bag' | 'checkout' | 'done'

export interface Entry {
  view: View
  productId: string | null
  /** The piece standing in the field. */
  garment: string
  /** What the collection is narrowed to. */
  filter: ShopFilter
  /** Set while the bag is open over the page. */
  bag?: BagStage
  /** Order number, on the confirmation only. */
  order?: string
  /** How far down the page was when it was left. */
  scroll: number
  /** Steps since the visitor arrived. The first entry is 0. */
  depth: number
  /** Depth of the entry this one closes back to: the page under the bag, the
   *  collection a piece was opened from, the page somebody left for the field. */
  base?: number
}

const START: Entry = { view: 'home', productId: null, garment: GARMENTS[0].id, filter: 'ALL', scroll: 0, depth: 0 }

const VIEWS: readonly View[] = ['home', 'shop', 'product', 'ghost', 'experience']
const FILTERS: readonly ShopFilter[] = ['ALL', 'outerwear', 'tailoring', 'knitwear', 'trousers']
const STAGES: readonly BagStage[] = ['bag', 'checkout', 'done']

/** Browsers keep entries across reloads and deploys, so nothing in one is trusted. */
function read(raw: unknown): Entry | null {
  if (typeof raw !== 'object' || raw === null) return null
  const r = raw as Record<string, unknown>
  const view = VIEWS.find(v => v === r.view)
  if (!view || typeof r.depth !== 'number') return null
  return {
    view,
    productId: typeof r.productId === 'string' ? r.productId : null,
    garment: (typeof r.garment === 'string' && getGarmentById(r.garment)?.id) || START.garment,
    filter: FILTERS.find(f => f === r.filter) ?? 'ALL',
    bag: STAGES.find(s => s === r.bag),
    order: typeof r.order === 'string' ? r.order : undefined,
    scroll: typeof r.scroll === 'number' ? r.scroll : 0,
    depth: r.depth,
    base: typeof r.base === 'number' && r.base < r.depth ? r.base : undefined,
  }
}

function write(how: 'pushState' | 'replaceState', next: Entry): Entry {
  // Safari refuses more than a hundred of these in half a minute. The page still changes.
  try { window.history[how](next, '') } catch { /* keep going */ }
  return next
}

// A reload keeps its entry, so it comes back to the same page.
let entry = write('replaceState', read(window.history.state) ?? START)

const listeners = new Set<() => void>()
function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
function show(next: Entry) {
  entry = next
  listeners.forEach(l => l())
}

/** Read part of the current entry. Re-renders only when that part changes. */
export function useEntry<T extends string | number | boolean | null | undefined>(pick: (e: Entry) => T): T {
  return useSyncExternalStore(subscribe, () => pick(entry))
}

export function currentEntry(): Entry {
  return entry
}

/** Notes how far down the page is. Silent: nothing on screen depends on it. */
function saveScroll() {
  const el = document.querySelector('[data-scroller]')
  if (el && el.scrollTop !== entry.scroll) entry = write('replaceState', { ...entry, scroll: el.scrollTop })
}

interface Landing {
  /** What to show if the browser turns out to have nothing to step back to. */
  otherwise: Partial<Entry>
  /** Written over the entry we land on. */
  stamp?: Partial<Entry>
  after?: () => void
  timer: number
}
let landing: Landing | null = null

/** One step on. Anything not given carries over, except the bag and the scroll. */
export function goTo(next: Partial<Entry>) {
  // A step back is still on its way; pushing now would send it to the wrong entry.
  if (landing) return
  saveScroll()
  show(write('pushState', {
    ...entry,
    bag: undefined,
    order: undefined,
    base: undefined,
    // The bag opens over the page, which stays where it is.
    scroll: next.view ? 0 : entry.scroll,
    ...next,
    depth: entry.depth + 1,
  }))
}

/** Change the current entry without adding one. */
export function amend(next: Partial<Entry>) {
  show(write('replaceState', { ...entry, ...next }))
}

/** Step back through the browser's history. */
export function stepBack(steps: number, how: Omit<Landing, 'timer'>) {
  if (landing) return
  // An embedded player can add entries of its own to the shared history. If the
  // step lands on one of those nothing arrives here, and nobody may be stuck.
  const timer = window.setTimeout(() => {
    landing = null
    amend({ base: undefined, ...how.otherwise })
    how.after?.()
  }, 500)
  landing = { ...how, timer }
  window.history.go(-steps)
}

/** Back to whatever this entry was opened over, or on to `otherwise`. */
export function leave(otherwise: Partial<Entry>) {
  if (entry.base === undefined) goTo(otherwise)
  else stepBack(entry.depth - entry.base, { otherwise })
}

window.addEventListener('popstate', () => {
  const { stamp, after, timer } = landing ?? {}
  window.clearTimeout(timer)
  landing = null
  // No state means a hash typed by hand: a new entry on the page we are on.
  const found = read(window.history.state) ?? write('replaceState', { ...entry, depth: entry.depth + 1 })
  // Only the field shows a garment. Everywhere else, remember the last one worn.
  const next = found.view === 'experience' ? found : { ...found, garment: entry.garment }
  show(stamp ? write('replaceState', { ...next, ...stamp }) : next)
  after?.()
})

// Only the current entry can be written to, and by the time Back is heard it has
// changed. So the position is noted whenever scrolling comes to rest.
let resting = 0
document.addEventListener('scroll', e => {
  if (!(e.target instanceof Element) || !e.target.matches('[data-scroller]')) return
  window.clearTimeout(resting)
  resting = window.setTimeout(saveScroll, 150)
}, { capture: true, passive: true })

// A double click is one request. Its first half can bring up another page, or the
// next stage of the bag, and the second half then lands on whatever has come to lie
// under the pointer: Pay, where Checkout was. So the second half goes nowhere if the
// first has moved the visitor on. Keys have no need of this: focus has moved on too.
//
// The browser counts clicks for a mouse but not always for a finger, so taps are
// told by time and place. 300 ms is what a phone itself takes for a double tap.
const DOUBLE_TAP_MS = 300
const SAME_SPOT_PX = 32
let press = { x: 0, y: 0, at: -DOUBLE_TAP_MS, depth: 0 }
window.addEventListener('click', e => {
  if (e.detail === 0) return
  const mouse = e instanceof PointerEvent && e.pointerType === 'mouse'
  const again = mouse
    ? e.detail > 1
    : e.timeStamp - press.at < DOUBLE_TAP_MS && Math.hypot(e.clientX - press.x, e.clientY - press.y) < SAME_SPOT_PX
  if (again && press.depth !== entry.depth) {
    press.at = e.timeStamp
    e.preventDefault()
    e.stopImmediatePropagation()
    return
  }
  press = { x: e.clientX, y: e.clientY, at: e.timeStamp, depth: entry.depth }
}, { capture: true })
