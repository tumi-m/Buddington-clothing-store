// FILE: src/components/FieldGate.tsx
// Stands in for the field while it is on its way, and when it does not arrive.
// The field is a separate download, so it can fail on its own: no signal, or a
// new release that has replaced the file this tab was going to ask for. Without
// a boundary here React would take the whole shop down with it.

import { Component, createRef } from 'react'
import type { ReactNode } from 'react'
import type { View } from '../types'
import { Nav } from './Nav'

// The bundler asks for a stylesheet once and never again, even if it failed, and
// the field without its styles is not the field. A failed one looks loaded from
// the outside, so the failure has to be caught as it happens.
const failedStyles = new Set<HTMLLinkElement>()
window.addEventListener('error', e => {
  if (e.target instanceof HTMLLinkElement && e.target.rel === 'stylesheet') failedStyles.add(e.target)
}, true)

/** Ask again for any stylesheet that did not arrive. */
export async function refetchStyles(): Promise<void> {
  const failed = [...failedStyles]
  failedStyles.clear()
  await Promise.all(failed.map(old => new Promise<void>((loaded, broke) => {
    const link = document.createElement('link')
    link.rel = 'stylesheet'
    link.crossOrigin = old.crossOrigin
    link.href = old.href
    link.onload = () => loaded()
    link.onerror = () => broke(new Error(`Could not load ${old.href}`))
    old.replaceWith(link)
  })))
}

/** The bar stays while the field loads, so there is always a way out. */
export function FieldLoading({ onNavigate }: { onNavigate: (v: View) => void }) {
  return (
    <div className="absolute inset-0 bg-ink text-paper">
      <Nav view="experience" onNavigate={onNavigate} />
      <p role="status" className="sr-only">Loading the field</p>
    </div>
  )
}

interface FieldGateProps {
  onNavigate: (v: View) => void
  onBack: () => void
  /** Called as Try again is pressed, and goes. Somebody has to take its focus. */
  onRetry: () => void
  /** Called on each failure, to line up a fresh copy for the next try. */
  onFail: () => void
  children: ReactNode
}

export class FieldGate extends Component<FieldGateProps, { broken: boolean; failures: number }> {
  state = { broken: false, failures: 0 }
  private action = createRef<HTMLButtonElement>()

  static getDerivedStateFromError() {
    return { broken: true }
  }

  componentDidCatch() {
    // After a failed retry the next thing to press takes the focus back, unless the
    // visitor has gone elsewhere in the meantime. Never the first time: that page
    // was only just opened, or reloaded.
    const action = this.action.current
    if (this.state.failures > 0 && document.activeElement?.contains(action)) action?.focus()
    this.setState(s => ({ failures: s.failures + 1 }))
    this.props.onFail()
  }

  render() {
    if (!this.state.broken) return this.props.children
    // Some browsers remember a failed file for as long as the page is open. The
    // second time, offer the one thing that clears that: but not to somebody
    // offline, who would be left with no page at all. A reload comes back here.
    const reload = this.state.failures > 1 && navigator.onLine
    return (
      <div className="absolute inset-0 flex flex-col overflow-y-auto bg-ink text-paper">
        <Nav view="experience" onNavigate={this.props.onNavigate} />
        <main id="main" className="gutter flex flex-1 flex-col justify-end gap-[min(2.5rem,6svh)] pb-[min(2.5rem,6svh)] pt-[min(3rem,6svh)]">
          <div role="alert">
            <h1 className="film-display text-[min(clamp(3rem,11vw,10rem),17svh)] uppercase">
              The field<br />did not load.
            </h1>
            <p id="field-fault" className="mt-[min(1.5rem,4svh)] max-w-[34rem] text-[1.05rem] leading-relaxed text-paper/85">
              {reload
                ? 'It failed again. Reloading the page may clear it. Your bag will still be here.'
                : 'Check your connection and try again. The rest of the shop still works.'}
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              ref={this.action}
              type="button"
              aria-describedby="field-fault"
              className="btn-on-dark"
              onClick={() => {
                if (reload) return window.location.reload()
                this.props.onRetry()
                this.setState({ broken: false })
              }}
            >
              {reload ? 'Reload the page' : 'Try again'}
            </button>
            <button
              type="button"
              onClick={this.props.onBack}
              className="min-h-[3rem] border border-white/40 px-6 font-bold transition-colors duration-150 hover:bg-white/10"
            >
              Back
            </button>
          </div>
        </main>
      </div>
    )
  }
}
