// FILE: src/components/Experience.tsx
// The field, with its controls. Loaded only when somebody goes there: nobody
// buying a coat should have to download a landscape first.

import { Component, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Canvas } from '@react-three/fiber'
import { PerformanceMonitor } from '@react-three/drei'
import '../experience.css'
import { FlightHUD } from './FlightHUD'
import { REST_FOV, restPosition } from './FlightRig'
import { InfoPanel } from './InfoPanel'
import { Nav } from './Nav'
import { Scene } from './Scene'
import { UI } from './UI'
import { useScrollFlight } from '../hooks/useScrollFlight'
import { FIELD_TONE } from '../world/tone'
import { GARMENTS } from '../data/garments'
import type { DayNight, View, Weather } from '../types'

interface ExperienceProps {
  garment: string
  onGarmentChange: (id: string) => void
  onNavigate: (v: View) => void
  onExit: () => void
}

/** The journey is the weather's, so each chapter brings its own. */
// One front, start to finish: cloud over the mountain, rain across the grass,
// the wind behind it, and the light that follows.
const CHAPTER_WEATHER: readonly { weather: Weather; wind: number }[] = [
  { weather: 'windy', wind: 0.2 },
  { weather: 'windy', wind: 0.35 },
  { weather: 'rain', wind: 0.5 },
  { weather: 'windy', wind: 1.0 },
  { weather: 'sunny', wind: 0.55 },
]

class Guard extends Component<{ fallback: ReactNode; children: ReactNode }, { broken: boolean }> {
  state = { broken: false }
  static getDerivedStateFromError() {
    return { broken: true }
  }
  render() {
    return this.state.broken ? this.props.fallback : this.props.children
  }
}

function canDraw(): boolean {
  try {
    return Boolean(document.createElement('canvas').getContext('webgl2'))
  } catch {
    return false
  }
}

export default function Experience({ garment, onGarmentChange, onNavigate, onExit }: ExperienceProps) {
  const [wind, setWind] = useState(0.35)
  const [weather, setWeather] = useState<Weather>('windy')
  const [dayNight, setDayNight] = useState<DayNight>('day')
  const [quality, setQuality] = useState<'high' | 'low'>(() =>
    window.matchMedia('(pointer: coarse)').matches ? 'low' : 'high')
  const [dpr, setDpr] = useState(() => Math.min(window.devicePixelRatio || 1, 1.75))
  const [showInfo, setShowInfo] = useState(false)
  const [ready, setReady] = useState(false)
  const [lost, setLost] = useState(false)
  const supported = useMemo(canDraw, [])
  const gauge = useRef(0)
  const flight = useScrollFlight(supported && !lost)

  // Under reduced motion the field holds still until it is asked not to.
  const [moving, setMoving] = useState(() => !window.matchMedia('(prefers-reduced-motion: reduce)').matches)

  useEffect(() => {
    if (flight.done) return
    const c = CHAPTER_WEATHER[flight.chapter]
    setWeather(c.weather)
    setWind(c.wind)
  }, [flight.chapter, flight.done])

  useEffect(() => {
    if (!flight.done || moving) return
    setWeather('sunny')
    setWind(0)
  }, [flight.done, moving])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Escape closes whatever is open on top first; only then does it leave.
      const covered = document.querySelector('[aria-hidden="false"] > [role="dialog"], .sound-panel.is-open, .xp-info')
      if (e.key === 'Escape' && !e.defaultPrevented && !covered) onExit()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onExit])

  const piece = GARMENTS.find(g => g.id === garment) ?? GARMENTS[0]
  const onReady = useCallback(() => setReady(true), [])
  const onError = useCallback(() => { setReady(true) }, [])

  const still = (
    <div className="xp-still">
      <img src={piece.image} alt={`${piece.name}, digital sample`} width={1200} height={1500} />
      <p>This browser could not draw the field, so here is the piece on its own. Everything else on the site still works.</p>
    </div>
  )

  return (
    <div className="xp" data-ready={ready || undefined}>
      <Nav view="experience" onNavigate={onNavigate} tone="loud" />
      <main id="main" className="xp-stage" aria-label={`${piece.name} standing in a field`}>
        {supported && !lost ? (
          <Guard fallback={still}>
            <Canvas
              shadows="soft"
              dpr={dpr}
              gl={{ antialias: true, alpha: false, powerPreference: 'high-performance', toneMapping: FIELD_TONE }}
              camera={{ position: restPosition(1.6), fov: REST_FOV, near: 0.08, far: 320 }}
              onCreated={({ gl }) => {
                gl.domElement.addEventListener('webglcontextlost', e => { e.preventDefault(); setLost(true) })
              }}
            >
              <PerformanceMonitor
                onDecline={() => setDpr(d => Math.max(0.85, d * 0.8))}
                onFallback={() => setQuality('low')}
                flipflops={3}
              />
              <Scene
                windStrength={wind}
                weather={weather}
                dayNight={dayNight}
                garment={piece.id}
                quality={quality}
                flightProgress={flight.progress}
                flightActive={!flight.done}
                moving={moving}
                gauge={gauge}
                onReady={onReady}
                onError={onError}
              />
            </Canvas>
            <FlightHUD progress={flight.progress} done={flight.done} chapter={flight.chapter} />
            <div className="xp-wait" aria-hidden={ready}><p>Walking out to the vlei</p></div>
          </Guard>
        ) : still}
      </main>
      <UI
        windStrength={wind}
        onWindChange={v => { setMoving(true); setWind(v) }}
        weather={weather}
        onWeatherChange={w => { setMoving(true); setWeather(w) }}
        dayNight={dayNight}
        onDayNightToggle={() => setDayNight(d => (d === 'day' ? 'night' : 'day'))}
        quality={quality}
        onQualityChange={setQuality}
        garments={GARMENTS}
        selectedGarment={piece.id}
        onGarmentChange={onGarmentChange}
        onInfoToggle={() => setShowInfo(v => !v)}
        showInfo={showInfo}
        gauge={gauge}
        flightActive={supported && !lost && !flight.done}
        chapter={flight.chapter}
        maxChapter={flight.maxChapter}
        onSkip={flight.skip}
      />
      {showInfo && <InfoPanel onClose={() => setShowInfo(false)} />}
    </div>
  )
}
