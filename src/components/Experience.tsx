// FILE: src/components/Experience.tsx
// The field, with its controls. Loaded only when somebody goes there: nobody
// buying a coat should have to download a landscape first.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas } from '@react-three/fiber'
import { PerformanceMonitor } from '@react-three/drei'
import '../experience.css'
import { FlightHUD } from './FlightHUD'
import { REST_FOV, restPosition } from './FlightRig'
import { Guard } from './Guard'
import { InfoPanel } from './InfoPanel'
import { Nav } from './Nav'
import { Scene } from './Scene'
import { UI } from './UI'
import { useScrollFlight } from '../hooks/useScrollFlight'
import { useSharpness } from '../hooks/useSharpness'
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

function canDraw(): boolean {
  try {
    return Boolean(document.createElement('canvas').getContext('webgl2'))
  } catch {
    return false
  }
}

/** Phones take the graphics context away from pages nobody is looking at. The
 *  field is set up again when somebody is; a machine that keeps losing it gets
 *  a photograph instead. */
function useDrawing(supported: boolean) {
  const [drawing, setDrawing] = useState<'live' | 'resting' | 'failed'>(supported ? 'live' : 'failed')
  const [take, setTake] = useState(0)
  const losses = useRef<number[]>([])

  const onLost = useCallback(() => {
    const now = performance.now()
    losses.current = [...losses.current.filter(t => now - t < 60_000), now]
    setTake(n => n + 1)
    setDrawing(losses.current.length > 2 ? 'failed' : 'resting')
  }, [])

  useEffect(() => {
    if (drawing !== 'resting') return
    let timer = 0
    const wake = () => {
      window.clearTimeout(timer)
      if (document.visibilityState === 'visible') timer = window.setTimeout(() => setDrawing('live'), 250)
    }
    wake()
    document.addEventListener('visibilitychange', wake)
    return () => { window.clearTimeout(timer); document.removeEventListener('visibilitychange', wake) }
  }, [drawing])

  return { drawing, setDrawing, take, onLost }
}

export default function Experience({ garment, onGarmentChange, onNavigate, onExit }: ExperienceProps) {
  const [wind, setWind] = useState(0.35)
  const [weather, setWeather] = useState<Weather>('windy')
  const [dayNight, setDayNight] = useState<DayNight>('day')
  const [quality, setQuality] = useState<'high' | 'low'>(() =>
    window.matchMedia('(pointer: coarse)').matches ? 'low' : 'high')
  const [showInfo, setShowInfo] = useState(false)
  const [ready, setReady] = useState(false)
  /** The piece that could not be fetched, if one could not. */
  const [missing, setMissing] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const supported = useMemo(canDraw, [])
  const { drawing, setDrawing, take, onLost } = useDrawing(supported)
  const drawn = drawing !== 'failed'
  const gauge = useRef(0)
  const flight = useScrollFlight(drawn)
  const { dpr, sharpen, monitor } = useSharpness(useCallback(() => setQuality('low'), []))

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
  const onReady = useCallback(() => { setReady(true); setMissing(null) }, [])
  const onError = useCallback((id: string) => { setReady(true); setMissing(id) }, [])

  return (
    <div className="xp" data-ready={ready || undefined}>
      <Nav view="experience" onNavigate={onNavigate} tone="loud" />
      <main id="main" className="xp-stage" aria-label={`${piece.name} standing in a field`}>
        {drawn ? (
          <>
            {drawing === 'live' && (
              <Guard key={take} fallback={null} onBreak={() => setDrawing('failed')}>
                <Canvas
                  shadows="soft"
                  dpr={dpr}
                  gl={{ antialias: true, alpha: false, powerPreference: 'high-performance', toneMapping: FIELD_TONE }}
                  camera={{ position: restPosition(1.6), fov: REST_FOV, near: 0.08, far: 320 }}
                  onCreated={({ gl }) => gl.domElement.addEventListener('webglcontextlost', () => {
                    // A canvas being put away also gives its context up.
                    if (!gl.domElement.isConnected) return
                    setReady(false)
                    onLost()
                  })}
                >
                  {/* Not while things are still arriving: that says nothing about the machine. */}
                  {ready && <PerformanceMonitor {...monitor} />}
                  <Scene
                    windStrength={wind}
                    weather={weather}
                    dayNight={dayNight}
                    garment={piece.id}
                    attempt={attempt}
                    quality={quality}
                    flightProgress={flight.progress}
                    flightActive={!flight.done}
                    moving={moving}
                    gauge={gauge}
                    onReady={onReady}
                    onError={onError}
                  />
                </Canvas>
              </Guard>
            )}
            <FlightHUD progress={flight.progress} done={flight.done} chapter={flight.chapter} />
            {missing === piece.id && (
              <div className="xp-missing" role="status">
                <p>{piece.name} did not arrive.</p>
                <button type="button" onClick={() => { setMissing(null); setAttempt(n => n + 1) }}>Try again</button>
              </div>
            )}
            <div className="xp-wait" aria-hidden={ready}><p>Walking out to the vlei</p></div>
          </>
        ) : (
          <div className="xp-still">
            <img src={piece.image} alt={`${piece.name}, digital sample`} width={1200} height={1500} />
          </div>
        )}
      </main>
      <UI
        windStrength={wind}
        onWindChange={v => { setMoving(true); setWind(v) }}
        weather={weather}
        onWeatherChange={w => { setMoving(true); setWeather(w) }}
        dayNight={dayNight}
        onDayNightToggle={() => setDayNight(d => (d === 'day' ? 'night' : 'day'))}
        quality={quality}
        onQualityChange={q => { setQuality(q); if (q === 'high') sharpen() }}
        garments={GARMENTS}
        selectedGarment={piece.id}
        onGarmentChange={onGarmentChange}
        onInfoToggle={() => setShowInfo(v => !v)}
        showInfo={showInfo}
        gauge={gauge}
        drawn={drawn}
        onRedraw={supported ? () => { setReady(false); setDrawing('live') } : undefined}
        flightActive={drawn && !flight.done}
        chapter={flight.chapter}
        maxChapter={flight.maxChapter}
        onSkip={flight.skip}
      />
      {showInfo && <InfoPanel onClose={() => setShowInfo(false)} />}
    </div>
  )
}
