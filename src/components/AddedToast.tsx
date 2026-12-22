// FILE: src/components/AddedToast.tsx
// Confirmation for "add to bag". It drops out of the bar under the bag, which
// is where the piece went, and offers the drawer rather than forcing it open.
//
// The outer element is a polite live region that is always in the tree, so the
// message is announced without anyone losing their place. CartContext owns the
// timer that retires it.

import { useCart, formatMoney } from '../cart/CartContext'
import { getSampleImage } from '../data/products'
import { AssetPlate } from './AssetPlate'

export function AddedToast() {
  const { justAdded, dismissJustAdded, open } = useCart()

  return (
    <div
      aria-live="polite"
      aria-atomic="true"
      className="safe-x pointer-events-none fixed inset-x-0 top-16 z-[56] flex justify-end"
    >
      {justAdded && (
        <div className="cell-in pointer-events-auto grid w-full grid-cols-[4.75rem_minmax(0,1fr)_2.75rem] border-b border-t border-white/25 bg-ink text-paper sm:w-[31rem] sm:grid-cols-[4.75rem_minmax(0,1fr)_auto_2.75rem] sm:border-l">
          <AssetPlate
            src={getSampleImage(justAdded.id) ?? (justAdded.image || undefined)}
            label={justAdded.code}
            tone="fog"
            className="max-sm:row-span-2"
          />
          <div className="flex min-w-0 flex-col justify-center px-3.5 py-3.5">
            <p className="truncate text-[1.1rem] font-extrabold uppercase leading-tight tracking-[-0.02em] [font-stretch:70%] [word-spacing:0.1em]">
              {justAdded.name}
            </p>
            <p className="mt-0.5 text-[0.9rem] leading-snug text-paper/80">
              {justAdded.size
                ? `Added in ${justAdded.size}. ${formatMoney(justAdded.price, justAdded.currency)}`
                : 'Added. Choose its size in the bag.'}
            </p>
          </div>
          <button
            onClick={() => { dismissJustAdded(); open() }}
            className="ring-in h-12 bg-accent-deep px-3.5 text-left text-[0.95rem] font-bold text-white transition-colors duration-150 hover:bg-paper hover:text-ink max-sm:order-last max-sm:col-span-2 sm:h-auto sm:px-6"
          >
            View bag
          </button>
          <button
            onClick={dismissJustAdded}
            aria-label="Dismiss"
            className="ring-in grid min-h-[2.75rem] place-items-center text-paper transition-colors duration-150 hover:bg-white/15"
          >
            <svg viewBox="0 0 14 14" className="h-3.5 w-3.5" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
              <path d="M1 1l12 12M13 1L1 13" />
            </svg>
          </button>
        </div>
      )}
    </div>
  )
}
