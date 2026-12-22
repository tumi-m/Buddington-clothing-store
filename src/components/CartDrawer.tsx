// FILE: src/components/CartDrawer.tsx
// The bag and checkout. One panel hung from the right edge of the bar, ruled
// into cells like every other page. Rendered at the app root so it sits above
// every view. Checkout is a self-contained demonstration with no payment
// backend: it validates the form, clears the bag and says so.
//
// The bag and the checkout are each a step in the browser's history (useEntry),
// so the phone's Back button goes checkout, bag, page.

import { useCallback, useEffect, useRef, useState } from 'react'
import type { MutableRefObject } from 'react'
import { useCart, formatMoney, lineKey } from '../cart/CartContext'
import type { CartItem } from '../cart/CartContext'
import { SIZES, getSampleImage } from '../data/products'
import { useDialogFocus } from '../hooks/useDialogFocus'
import { amend, currentEntry, goTo, stepBack, useEntry } from '../hooks/useEntry'
import type { BagStage } from '../hooks/useEntry'
import { ApplePayButton } from './ApplePayButton'
import { AssetPlate } from './AssetPlate'

const CLOSE_MS = 240
/** Long enough to see that the checkout has opened. */
const LOOK_MS = 600

const TITLE = 'font-extrabold uppercase tracking-[-0.02em] [word-spacing:0.1em]'
const SLAB =
  'gauge-host ring-in flex h-[4.5rem] w-full items-center justify-between bg-accent-deep px-4 text-left text-white ' +
  'transition-colors duration-150 hover:bg-ink sm:px-6 disabled:cursor-not-allowed disabled:bg-fog disabled:text-mute'

const HEAD_CELL =
  'ring-in border-l border-white/20 px-3.5 text-[0.95rem] font-bold uppercase tracking-[-0.01em] ' +
  'transition-colors duration-150 hover:bg-white/10 sm:px-6 sm:text-[1rem]'

/** What the visitor has typed at the checkout, by field name. */
type Typed = Record<string, string>

export function CartDrawer() {
  const { items, count, subtotal, isOpen, close, setQty, setSize, removeItem, clear } = useCart()
  const asked = useEntry(e => e.bag)
  const order = useEntry(e => e.order)
  const panelRef = useRef<HTMLElement>(null)

  // Going Forward can ask for a checkout with nothing left to pay for, or with a
  // size still to choose. That step is the bag from then on: a checkout nobody
  // asked for must not open the moment the size is chosen.
  const payable = items.length > 0 && items.every(i => i.size)
  const wanted = asked === 'checkout' && !payable ? 'bag' : asked
  useEffect(() => {
    if (asked === 'checkout' && !payable) amend({ bag: 'bag' })
  }, [asked, payable])
  // Leaving, the panel keeps its last face until it has slid away.
  const [last, setLast] = useState<{ stage: BagStage; order?: string }>({ stage: 'bag' })
  const shown = wanted ? { stage: wanted, order } : last
  const { stage } = shown
  useEffect(() => {
    if (wanted) {
      setLast({ stage: wanted, order })
      return
    }
    const id = window.setTimeout(() => setLast({ stage: 'bag' }), CLOSE_MS)
    return () => window.clearTimeout(id)
  }, [wanted, order])

  // Focus enters the panel on open, is trapped while open, and returns to the
  // control that opened it on close, or to the bag if that has gone.
  useDialogFocus(panelRef, isOpen, '[data-bag-button]')

  // From one stage to the next the pressed button goes. Focus moves to the head
  // of the new stage. Opening the panel is useDialogFocus's business.
  const before = useRef<BagStage>()
  useEffect(() => {
    if (before.current && wanted && before.current !== wanted) {
      panelRef.current?.querySelector<HTMLElement>('[data-stage-head]')?.focus({ preventScroll: true })
    }
    before.current = wanted
  }, [wanted])

  // Kept here, and only here, so checking a size in the bag or closing the panel
  // does not cost anybody the form. Never written to storage: it has a card in it.
  const typed = useRef<Typed>({})

  const onPlaced = useCallback(() => {
    const placed = { bag: 'done', order: String(Math.floor(Math.random() * 9000) + 1000) } as const
    // The confirmation takes the bag's place in the history, so Back from it is
    // the shop and not a checkout for an order already placed.
    stepBack(1, {
      otherwise: placed,
      stamp: placed,
      after: () => {
        typed.current = {}
        clear()
      },
    })
  }, [clear])

  useEffect(() => {
    if (!isOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return
      // Handled here, so nothing behind the panel closes on the same press.
      e.preventDefault()
      close()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, close])

  return (
    // Hidden, not just transparent, when closed: that is what keeps its controls
    // out of the tab order. Leaving, it waits for the panel to slide away first.
    <div
      className={`fixed inset-0 z-[60] ${isOpen ? '' : 'pointer-events-none invisible'}`}
      style={isOpen ? undefined : { transition: `visibility 0s linear ${CLOSE_MS}ms` }}
      aria-hidden={!isOpen}
    >
      <div
        onClick={close}
        className={`absolute inset-0 bg-ink/60 transition-opacity duration-200 ease-out motion-reduce:transition-none ${
          isOpen ? 'opacity-100' : 'opacity-0'
        }`}
      />

      <aside
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="Shopping bag"
        // The ink edge is as wide as a phone's cutout when it lies on that side, and
        // nothing otherwise.
        className={`absolute right-0 top-0 flex h-full w-full flex-col border-r-[length:var(--cut-r)] border-ink bg-paper text-ink transition-transform duration-[240ms] ease-[cubic-bezier(0.2,0.7,0.2,1)] motion-reduce:transition-none sm:w-[calc(33rem+var(--cut-r))] ${
          isOpen ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        <div className="flex h-16 shrink-0 items-stretch justify-between bg-ink text-paper">
          <h2 className={`flex items-center px-4 text-[1.2rem] [font-stretch:112%] sm:px-6 sm:text-[1.35rem] ${TITLE}`}>
            {stage === 'checkout' ? 'Checkout' : stage === 'done' ? 'Order placed' : 'Bag'}
            {stage === 'bag' && count > 0 && <span className="ml-[0.4em] tabular-nums">{count}</span>}
          </h2>
          <div className="flex items-stretch">
            {stage === 'checkout' && (
              <button onClick={() => stepBack(1, { otherwise: { bag: 'bag' } })} aria-label="Back to bag" className={HEAD_CELL}>
                Back
              </button>
            )}
            <button onClick={close} aria-label="Close bag" className={HEAD_CELL}>
              Close
            </button>
          </div>
        </div>

        {stage === 'bag' && (
          <BagStage
            items={items}
            count={count}
            subtotal={subtotal}
            setQty={setQty}
            setSize={setSize}
            removeItem={removeItem}
            onCheckout={() => goTo({ bag: 'checkout', base: currentEntry().base })}
            onLeave={close}
          />
        )}
        {stage === 'checkout' && (
          <CheckoutStage
            items={items}
            subtotal={subtotal}
            typed={typed}
            live={wanted === 'checkout'}
            onPlaced={onPlaced}
          />
        )}
        {stage === 'done' && <DoneStage order={shown.order} onClose={close} />}
      </aside>
    </div>
  )
}

// ── Bag ──────────────────────────────────────────────────────────────────────

interface BagStageProps {
  items: CartItem[]
  count: number
  subtotal: number
  setQty: (key: string, qty: number) => void
  setSize: (key: string, size: string) => void
  removeItem: (key: string) => void
  onCheckout: () => void
  onLeave: () => void
}

function BagStage({ items, count, subtotal, setQty, setSize, removeItem, onCheckout, onLeave }: BagStageProps) {
  const headRef = useRef<HTMLElement | null>(null)
  // Sizing or removing a line takes the pressed control away with it. Focus goes
  // to the list, or to what is said in its place when that was the last one.
  const keepFocus = () => requestAnimationFrame(() => headRef.current?.focus({ preventScroll: true }))

  if (items.length === 0) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-5 pt-[min(2.5rem,6svh)] sm:px-6">
          <p
            ref={el => { headRef.current = el }}
            data-stage-head
            tabIndex={-1}
            className={`text-[min(clamp(2.8rem,13vw,4.6rem),16svh)] leading-[0.88] tracking-[-0.035em] [font-stretch:112%] ${TITLE}`}
          >
            Nothing<br />in here<br />yet.
          </p>
        </div>
        <button onClick={onLeave} className={`${SLAB} shrink-0`}>
          <span className={`add-word gauge text-[1.3rem] ${TITLE}`}>Keep looking</span>
        </button>
      </div>
    )
  }

  const currency = items[0]?.currency ?? '£'
  const unsized = items.filter(i => !i.size).length

  return (
    <>
      <ul ref={el => { headRef.current = el }} data-stage-head tabIndex={-1} aria-label="Pieces in the bag" className="min-h-0 flex-1 overflow-y-auto outline-none">
        {items.map(item => {
          const key = lineKey(item)
          return (
            <Line
              key={key}
              item={item}
              onQty={q => { setQty(key, q); if (q < 1) keepFocus() }}
              onSize={s => { setSize(key, s); keepFocus() }}
              onRemove={() => { removeItem(key); keepFocus() }}
            />
          )
        })}
      </ul>

      <div className="shrink-0 border-t border-ink pb-[env(safe-area-inset-bottom)]">
        <Total label="Subtotal" note={`${count} ${count === 1 ? 'piece' : 'pieces'}`} amount={formatMoney(subtotal, currency)} />
        <p role="status" className={`px-4 pb-4 text-[0.95rem] leading-snug sm:px-6 ${unsized > 0 ? 'font-semibold text-signal' : 'text-mute'}`}>
          {unsized > 0
            ? `Choose a size for ${unsized} item${unsized === 1 ? '' : 's'} to continue`
            : 'This is a demonstration store. Nothing is added for tax or delivery.'}
        </p>
        <button onClick={onCheckout} disabled={unsized > 0} className={SLAB}>
          <span className={`add-word gauge text-[1.4rem] ${TITLE}`}>Checkout</span>
        </button>
      </div>
    </>
  )
}

interface LineProps {
  item: CartItem
  onQty: (qty: number) => void
  onSize: (size: string) => void
  onRemove: () => void
}

const STEP = 'ring-in grid h-11 w-11 place-items-center text-[1.25rem] font-light transition-colors duration-150 hover:bg-ink hover:text-paper'

function Line({ item, onQty, onSize, onRemove }: LineProps) {
  return (
    <li className="grid grid-cols-[5.5rem_minmax(0,1fr)] border-b min-[400px]:grid-cols-[6.5rem_minmax(0,1fr)] border-ink sm:grid-cols-[8rem_minmax(0,1fr)]">
      <AssetPlate
        src={getSampleImage(item.id) ?? (item.image || undefined)}
        label={item.code}
        tone="fog"
        className="h-full min-h-[8.75rem] border-r border-ink"
      />
      <div className="flex min-w-0 flex-col justify-between">
        <div className="px-3.5 pb-3 pt-3 sm:px-4">
          <div className="flex items-baseline justify-between gap-3">
            <p className={`text-[1.2rem] leading-[1] [font-stretch:70%] sm:text-[1.35rem] ${TITLE}`}>{item.name}</p>
            <p className="shrink-0 text-[1.05rem] font-semibold tabular-nums">{formatMoney(item.price * item.qty, item.currency)}</p>
          </div>
          <p className="mt-1.5 flex flex-wrap items-baseline gap-x-3 text-[0.92rem] text-mute">
            {item.size && <span className="font-semibold text-ink">Size {item.size}</span>}
            <span className="font-mono text-[0.8rem]">{item.code}</span>
            {item.qty > 1 && <span className="tabular-nums">{formatMoney(item.price, item.currency)} each</span>}
          </p>
        </div>

        {/* A line added by quick-add has no size yet. Ask here rather than
            guessing one on the customer's behalf. */}
        {!item.size && (
          <div role="group" aria-label={`Choose a size for ${item.name}`}>
            <p className="px-3.5 pb-2 text-[0.92rem] font-semibold text-signal sm:px-4">Choose a size</p>
            <div className="grid grid-cols-5 gap-px border-t border-ink bg-ink">
              {SIZES.map(s => (
                <button
                  key={s}
                  onClick={() => onSize(s)}
                  aria-label={`Set size ${s} for ${item.name}`}
                  className="gauge-host ring-in h-11 bg-paper text-[1rem] font-bold transition-colors duration-150 hover:bg-ink hover:text-paper"
                >
                  <span className="size-word gauge">{s}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="flex items-stretch border-t border-ink">
          <button onClick={() => onQty(item.qty - 1)} aria-label={`Decrease quantity of ${item.name}`} className={STEP}>−</button>
          <span className="grid w-10 place-items-center text-[1.05rem] font-semibold tabular-nums">{item.qty}</span>
          <button onClick={() => onQty(item.qty + 1)} aria-label={`Increase quantity of ${item.name}`} className={`${STEP} !w-[2.8rem] border-r border-ink`}>+</button>
          <button
            onClick={onRemove}
            aria-label={`Remove ${item.name} from bag`}
            className="ring-in ml-auto border-l border-ink px-4 text-[0.92rem] font-semibold transition-colors duration-150 hover:bg-ink hover:text-paper"
          >
            Remove
          </button>
        </div>
      </div>
    </li>
  )
}

function Total({ label, note, amount }: { label: string; note: string; amount: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 px-4 pb-1.5 pt-4 sm:px-6">
      <p className="text-[1.05rem] font-semibold">
        {label} <span className="ml-2 font-normal text-mute">{note}</span>
      </p>
      <p className="text-[2rem] font-extrabold leading-none tracking-[-0.03em] tabular-nums">{amount}</p>
    </div>
  )
}

// ── Checkout ─────────────────────────────────────────────────────────────────

interface FieldSpec {
  name: string
  label: string
  type?: string
  autoComplete?: string
  inputMode?: 'numeric' | 'email'
  placeholder?: string
  /** Sits beside the next half field from phone width up. */
  half?: boolean
  /** Returns what is wrong, in the customer's words, or nothing. */
  check: (value: string) => string | undefined
}

const need = (message: string) => (v: string) => (v ? undefined : message)
const digits = (v: string) => v.replace(/\D/g, '')

const GROUPS: { legend: string; note?: string; fields: FieldSpec[] }[] = [
  {
    legend: 'Contact',
    fields: [
      {
        name: 'email', label: 'Email', type: 'email', autoComplete: 'email', inputMode: 'email',
        check: v => (!v ? 'Enter your email' : /^\S+@\S+\.\S+$/.test(v) ? undefined : 'That email is missing something'),
      },
    ],
  },
  {
    legend: 'Shipping',
    fields: [
      { name: 'first', label: 'First name', autoComplete: 'given-name', half: true, check: need('Enter a first name') },
      { name: 'last', label: 'Last name', autoComplete: 'family-name', half: true, check: need('Enter a last name') },
      { name: 'address', label: 'Address', autoComplete: 'street-address', check: need('Enter an address') },
      { name: 'city', label: 'City', autoComplete: 'address-level2', half: true, check: need('Enter a city') },
      { name: 'postcode', label: 'Postcode', autoComplete: 'postal-code', half: true, check: need('Enter a postcode') },
    ],
  },
  {
    legend: 'Payment',
    note: 'Any made-up number will do.',
    fields: [
      {
        name: 'card', label: 'Card number', inputMode: 'numeric', autoComplete: 'off', placeholder: '0000 0000 0000 0000',
        check: v => (!v ? 'Enter a card number' : digits(v).length >= 12 && digits(v).length <= 19 ? undefined : 'A card number has 12 to 19 digits'),
      },
      {
        name: 'exp', label: 'Expiry', inputMode: 'numeric', autoComplete: 'off', placeholder: 'MM / YY', half: true,
        check: v => (!v ? 'Enter the expiry' : /^(0[1-9]|1[0-2])\s*\/?\s*\d{2}$/.test(v) ? undefined : 'Use month and year, as 09 / 43'),
      },
      {
        name: 'cvc', label: 'CVC', inputMode: 'numeric', autoComplete: 'off', placeholder: '000', half: true,
        check: v => (!v ? 'Enter the CVC' : /^\d{3,4}$/.test(v) ? undefined : 'Three or four digits'),
      },
    ],
  },
]

interface CheckoutStageProps {
  items: CartItem[]
  subtotal: number
  typed: MutableRefObject<Typed>
  /** False once the visitor has gone back or closed the panel. */
  live: boolean
  onPlaced: () => void
}

function CheckoutStage({ items, subtotal, typed, live, onPlaced }: CheckoutStageProps) {
  const [submitting, setSubmitting] = useState(false)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const openedAt = useRef(performance.now())
  const currency = items[0]?.currency ?? '£'
  const count = items.reduce((n, i) => n + i.qty, 0)
  const wrong = Object.keys(errors).length
  const pieces = `${count} ${count === 1 ? 'piece' : 'pieces'}`
  const fix = `${wrong} ${wrong === 1 ? 'field needs' : 'fields need'}`

  // No backend. A brief delay reads as processing, and leaving calls it off:
  // nobody who has walked away from the till has bought anything.
  useEffect(() => {
    if (!submitting) return
    if (!live) {
      setSubmitting(false)
      return
    }
    const id = window.setTimeout(onPlaced, 900)
    return () => window.clearTimeout(id)
  }, [submitting, live, onPlaced])

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    // Pay comes up where Checkout was. With the form already filled in, a second
    // press meant for Checkout would place the order before anybody had seen it.
    if (submitting || performance.now() - openedAt.current < LOOK_MS) return
    const form = e.currentTarget
    const data = new FormData(form)
    const found: Record<string, string> = {}
    for (const f of GROUPS.flatMap(g => g.fields)) {
      const problem = f.check(String(data.get(f.name) ?? '').trim())
      if (problem) found[f.name] = problem
    }
    setErrors(found)
    const first = Object.keys(found)[0]
    if (first) {
      const input = form.querySelector<HTMLInputElement>(`[name="${first}"]`)
      input?.focus({ preventScroll: true })
      // The errors change the height of the form, so bring the whole cell clear
      // of the pay bar once they are drawn.
      requestAnimationFrame(() => input?.closest('label')?.scrollIntoView({ block: 'center' }))
      return
    }
    setSubmitting(true)
  }

  const onType = (name: string, value: string) => {
    typed.current[name] = value
    if (!errors[name]) return
    const { [name]: _gone, ...rest } = errors
    setErrors(rest)
  }

  return (
    <form onSubmit={onSubmit} noValidate className="flex min-h-0 flex-1 flex-col">
      {/* Only the pay bar stays put, so the fields get the height. The large
          total is there where it fits whole; elsewhere the bar says it all. */}
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto [scroll-padding:1rem_0_2rem]">
        {/* Express checkout. Renders only where Apple Pay genuinely works. */}
        <ApplePayButton items={items} subtotal={subtotal} currency={currency} onPaid={onPlaced} />

        {/* Said plainly, because a card form that looks real and takes nothing
            is worse than one that admits what it is. */}
        <p data-stage-head tabIndex={-1} className="text-balance border-b border-ink bg-fog px-4 py-3.5 text-[0.95rem] leading-snug outline-none sm:px-6">
          Demonstration checkout: no card is charged and no details are sent anywhere.
        </p>

        {GROUPS.map(g => (
          <fieldset key={g.legend} className="min-w-0 shrink-0">
            <legend className={`float-left w-full px-4 pb-2.5 pt-5 text-[1.3rem] leading-none [font-stretch:70%] sm:px-6 ${TITLE}`}>
              {g.legend}
              {g.note && <span className="ml-3 text-[0.92rem] font-normal normal-case tracking-normal text-mute [font-stretch:100%] [word-spacing:normal]">{g.note}</span>}
            </legend>
            <div className="clear-both grid grid-cols-2 gap-px border-y border-ink bg-ink">
              {g.fields.map(f => (
                <Field key={f.name} spec={f} initial={typed.current[f.name]} error={errors[f.name]} onType={v => onType(f.name, v)} />
              ))}
            </div>
          </fieldset>
        ))}

        <p role="alert" className="sr-only">{wrong > 0 ? `${fix} another look.` : ''}</p>
        <div aria-hidden="true" className="checkout-room" />
        <div className="checkout-total mt-auto pt-5">
          <div className="border-t border-ink pb-1.5">
            <Total label="Total" note={pieces} amount={formatMoney(subtotal, currency)} />
            <p aria-hidden="true" className="min-h-[1rem] px-6 pb-2.5 text-[0.95rem] font-semibold leading-snug text-signal">
              {wrong > 0 && `${fix} another look.`}
            </p>
          </div>
        </div>
      </div>

      <div className="shrink-0 bg-accent-deep pb-[env(safe-area-inset-bottom)]">
        <button type="submit" aria-disabled={submitting} className={SLAB}>
          <span className={`add-word gauge text-[1.4rem] ${TITLE}`}>
            {submitting ? 'Processing' : `Pay ${formatMoney(subtotal, currency)}`}
          </span>
          <span aria-hidden="true" className="checkout-note text-[0.95rem] font-semibold">
            {wrong > 0 ? `${wrong} to fix` : pieces}
          </span>
        </button>
      </div>
    </form>
  )
}

interface FieldProps {
  spec: FieldSpec
  /** What was typed here last time. */
  initial?: string
  error?: string
  onType: (value: string) => void
}

function Field({ spec, initial, error, onType }: FieldProps) {
  const { name, label, half, type = 'text', autoComplete, inputMode, placeholder } = spec
  const errorId = `${name}-error`
  return (
    <label className={`field relative block bg-paper px-4 pb-2 pt-2.5 sm:px-6 ${half ? '' : 'col-span-2'} ${error ? 'is-wrong' : ''}`}>
      <span className="flex flex-wrap items-baseline justify-between gap-x-3 text-[0.9rem] leading-tight">
        <span className={error ? 'font-semibold text-signal' : 'text-mute'}>{label}</span>
        {error && <span id={errorId} className="font-semibold text-signal">{error}</span>}
      </span>
      <input
        name={name}
        type={type}
        autoComplete={autoComplete}
        inputMode={inputMode}
        placeholder={placeholder}
        defaultValue={initial}
        required
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        onChange={e => onType(e.target.value)}
        className="mt-0.5 h-8 w-full bg-transparent text-[1.12rem] font-medium text-ink outline-none placeholder:font-normal placeholder:text-mute"
      />
    </label>
  )
}

// ── Confirmation ─────────────────────────────────────────────────────────────

function DoneStage({ order, onClose }: { order?: string; onClose: () => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-accent-deep text-white">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-5 pt-[min(2.5rem,6svh)] sm:px-6">
        <p
          data-stage-head
          tabIndex={-1}
          className={`type-opens text-[min(clamp(3.4rem,17vw,6.4rem),16svh)] leading-[0.84] tracking-[-0.04em] outline-none ${TITLE}`}
        >
          Thank<br />you.
        </p>
        <p className="mt-[min(1.75rem,4svh)] max-w-[26rem] text-[1.1rem] leading-relaxed">
          {order
            ? <>Order <span className="font-mono text-[1rem]">BDG-{order}</span> is placed.</>
            : 'Your order is placed.'}{' '}
          This was a demonstration, so nothing was charged and no email is on its way.
        </p>
      </div>
      <button
        onClick={onClose}
        className="gauge-host ring-in flex h-[4.5rem] w-full shrink-0 items-center bg-paper px-4 text-left text-ink transition-colors duration-150 hover:bg-ink hover:text-paper sm:px-6"
        style={{ '--focus': '#3a56e0' } as React.CSSProperties}
      >
        <span className={`add-word gauge text-[1.4rem] ${TITLE}`}>Continue</span>
      </button>
    </div>
  )
}
