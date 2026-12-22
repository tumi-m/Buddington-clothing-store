// FILE: src/components/UI.tsx
// The instrument strip under the picture. It has its own ground, so nothing is
// ever read through the landscape. The piece's name is the wind gauge: its
// width axis is driven by the air speed actually reaching the garment.

import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent, MutableRefObject } from 'react'
import type { DayNight, Weather } from '../types'
import type { Garment } from '../data/garments'
import { useCart } from '../cart/CartContext'
import { CHAPTERS } from './FlightHUD'
import { GarmentStrip } from './GarmentStrip'

interface UIProps {
  windStrength: number
  onWindChange: (v: number) => void
  weather: Weather
  onWeatherChange: (w: Weather) => void
  dayNight: DayNight
  onDayNightToggle: () => void
  quality: 'high' | 'low'
  onQualityChange: (q: 'high' | 'low') => void
  garments: Garment[]
  selectedGarment: string
  onGarmentChange: (id: string) => void
  onInfoToggle: () => void
  showInfo: boolean
  /** Air speed at the garment, m/s. */
  gauge: MutableRefObject<number>
  /** False where the field cannot be drawn: there is then nothing to control. */
  drawn: boolean
  onRedraw?: () => void
  /** While the flight runs, this strip shows the flight log instead. */
  flightActive: boolean
  chapter: number
  maxChapter: number
  onSkip: () => void
}

const WEATHERS: readonly { id: Weather; word: string }[] = [
  { id: 'sunny', word: 'Clear' },
  { id: 'windy', word: 'Wind' },
  { id: 'rain', word: 'Rain' },
  { id: 'snow', word: 'Snow' },
  { id: 'hail', word: 'Hail' },
]

// ── Gale trial: hold each piece above the mark, and the rail remembers it ────
const GALE = 0.9
const HOLD_S = 6
const HELD_KEY = 'buddington-held'

function readHeld(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(HELD_KEY) ?? '[]')
    return Array.isArray(saved) ? saved.filter((id): id is string => typeof id === 'string') : []
  } catch { return [] }
}

/** One trial per piece. Only counts while the visitor is driving: the scripted
 *  flight also reaches gale force, and must not award itself. */
function useGaleTrial(id: string, wind: number, armed: boolean) {
  const [held, setHeld] = useState(readHeld)
  const [left, setLeft] = useState(HOLD_S)
  const earned = held.includes(id)
  const atGale = armed && wind >= GALE

  useEffect(() => {
    setLeft(HOLD_S)
    if (earned || !atGale) return
    const started = performance.now()
    const timer = window.setInterval(() => {
      const s = (performance.now() - started) / 1000
      setLeft(Math.max(0, HOLD_S - s))
      if (s < HOLD_S) return
      window.clearInterval(timer)
      setHeld(was => {
        const now = was.includes(id) ? was : [...was, id]
        try { localStorage.setItem(HELD_KEY, JSON.stringify(now)) } catch { /* private mode */ }
        return now
      })
    }, 100)
    return () => window.clearInterval(timer)
  }, [id, earned, atGale])

  return { held, earned, left, atGale }
}

export function UI(p: UIProps) {
  const { addItem } = useCart()
  const trial = useGaleTrial(p.selectedGarment, p.windStrength, !p.flightActive)
  const heldCount = p.garments.filter(g => trial.held.includes(g.id)).length
  const tally = heldCount === p.garments.length ? `All ${heldCount}.` : `${heldCount}\u00a0of\u00a0${p.garments.length}.`
  const name = useRef<HTMLHeadingElement>(null)
  const speed = useRef<HTMLSpanElement>(null)
  const lastWind = useRef(0.55)
  const { gauge } = p

  // The gauge writes straight to the DOM: sixty updates a second is not state.
  useEffect(() => {
    let raf = 0
    let shown = 0
    let said = ''
    const tick = () => {
      shown += (gauge.current - shown) * 0.12
      name.current?.style.setProperty('--w', String(Math.round(62 + Math.min(1, shown / 27) * 63)))
      const text = shown.toFixed(1)
      if (speed.current && text !== said) speed.current.textContent = said = text
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [gauge])

  const i = Math.max(0, p.garments.findIndex(g => g.id === p.selectedGarment))
  const piece = p.garments[i]
  const step = (by: number) => p.onGarmentChange(p.garments[(i + by + p.garments.length) % p.garments.length].id)
  const on = p.windStrength > 0

  // One tab stop for the weather; the arrows move along it.
  const onWeatherKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const by = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0
    if (!by || !(e.target instanceof HTMLElement) || e.target.getAttribute('role') !== 'radio') return
    e.preventDefault()
    const at = WEATHERS.findIndex(w => w.id === p.weather)
    const next = (at + by + WEATHERS.length) % WEATHERS.length
    p.onWeatherChange(WEATHERS[next].id)
    e.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]')[next]?.focus()
  }

  return (
    <section className="xp-strip" aria-label="Controls" data-flight-ignore>
      <div className="xp-cell xp-name">
        <h1 ref={name} className="xp-title">{piece.name}</h1>
        <div className="xp-buy">
          <p>
            <span className="xp-code">{piece.code}</span>
            <span className="xp-price">{piece.price}</span>
          </p>
          <button
            type="button"
            className="xp-add"
            aria-label={`Add to bag: ${piece.name}`}
            onClick={() => addItem({
              id: piece.id, code: piece.code, name: piece.name, price: piece.priceValue, currency: piece.currency, image: piece.image,
            })}
          >
            Add to bag
          </button>
        </div>
      </div>

      <div className="xp-cell xp-pieces">
        <button type="button" className="xp-step ring-in" aria-label="Previous piece" onClick={() => step(-1)}>
          <Arrow back />
        </button>
        <GarmentStrip garments={p.garments} selectedId={piece.id} held={trial.held} onSelect={p.onGarmentChange} />
        <button type="button" className="xp-step ring-in" aria-label="Next piece" onClick={() => step(1)}>
          <Arrow />
        </button>
      </div>

      {!p.drawn ? (
        <div className="xp-cell xp-log">
          <p className="xp-undrawn">This browser could not draw the field. Here is the piece on its own.</p>
          {p.onRedraw && <button type="button" className="xp-skip" onClick={p.onRedraw}>Try again</button>}
        </div>
      ) : p.flightActive ? (
        <div className="xp-cell xp-log">
          <div>
            <p className="xp-label">Flight log</p>
            <p className="xp-chapter" aria-live="polite">{CHAPTERS[p.chapter].name}</p>
          </div>
          <ol className="xp-marks" aria-label={`Chapter ${p.chapter + 1} of ${CHAPTERS.length}`}>
            {CHAPTERS.map((c, k) => (
              <li key={c.name} data-on={k <= p.maxChapter || undefined} data-now={k === p.chapter || undefined} />
            ))}
          </ol>
          <button type="button" className="xp-skip" onClick={p.onSkip}>Skip to the garment</button>
        </div>
      ) : (
        <div className="xp-cell xp-controls">
          <div className="xp-weather" role="radiogroup" aria-label="Weather" onKeyDown={onWeatherKey}>
            {WEATHERS.map(w => (
              <button
                key={w.id}
                type="button"
                role="radio"
                aria-checked={p.weather === w.id}
                tabIndex={p.weather === w.id ? 0 : -1}
                className="ring-in"
                onClick={() => p.onWeatherChange(w.id)}
              >
                {w.word}
              </button>
            ))}
            <button type="button" className="xp-night ring-in" aria-pressed={p.dayNight === 'night'} onClick={p.onDayNightToggle}>
              Night
            </button>
          </div>

          <div className="xp-wind">
            <button
              type="button"
              className="xp-power ring-in"
              aria-pressed={on}
              onClick={() => {
                if (on) lastWind.current = p.windStrength
                p.onWindChange(on ? 0 : lastWind.current || 0.55)
              }}
            >
              Wind machine <b>{on ? 'on' : 'off'}</b>
            </button>
            <div className="xp-slide">
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={p.windStrength}
                aria-label="Wind machine power"
                aria-valuetext={`${Math.round(p.windStrength * 100)} percent`}
                style={{ '--v': p.windStrength } as React.CSSProperties}
                onChange={e => p.onWindChange(Number(e.target.value))}
              />
              <span className="xp-mark" aria-hidden="true" data-lit={trial.atGale || trial.earned || undefined} />
            </div>
            <p className="xp-speed"><span ref={speed}>0.0</span> m/s</p>
          </div>

          <div className="xp-foot">
            <p className="xp-trial">
              {trial.earned ? (
                <><b>Held at gale for six seconds.</b> {tally}</>
              ) : trial.atGale ? (
                <>Hold it there. <b className="tabular-nums">{trial.left.toFixed(1)} s</b></>
              ) : (
                heldCount > 0 ? `Gale trial: hold each piece past the mark. ${tally}` : 'Gale trial: hold the machine past the mark for six seconds.'
              )}
            </p>
            <span className="sr-only" role="status">
              {trial.earned ? `Held at gale. ${tally}` : trial.atGale ? 'At gale. Hold it there for six seconds.' : ''}
            </span>
            <button type="button" onClick={() => p.onQualityChange(p.quality === 'high' ? 'low' : 'high')}>
              Detail <b>{p.quality === 'high' ? 'full' : 'light'}</b>
            </button>
            <button type="button" aria-expanded={p.showInfo} onClick={p.onInfoToggle}>How it works</button>
          </div>
        </div>
      )}
    </section>
  )
}

function Arrow({ back = false }: { back?: boolean }) {
  return (
    <svg width="22" height="14" viewBox="0 0 22 14" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" style={back ? { transform: 'scaleX(-1)' } : undefined}>
      <path d="M0 7h20M14 1l6 6-6 6" />
    </svg>
  )
}
