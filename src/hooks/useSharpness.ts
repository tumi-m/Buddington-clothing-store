// FILE: src/hooks/useSharpness.ts
// How finely to draw the field. Resolution gives way first and comes back when
// there is room for it; detail is only lowered when resolution has run out.

import { useCallback, useMemo, useRef, useState } from 'react'
import type { ComponentProps } from 'react'
import type { PerformanceMonitor } from '@react-three/drei'
import { clock } from '../world/clock'

type MonitorProps = Pick<ComponentProps<typeof PerformanceMonitor>, 'bounds' | 'onDecline' | 'onIncline'>

export interface Sharpness {
  dpr: number
  /** Start again from the sharpest picture: the visitor has asked for it. */
  sharpen: () => void
  monitor: MonitorProps
}

export function useSharpness(giveUpDetail: () => void): Sharpness {
  const best = useMemo(() => Math.min(window.devicePixelRatio || 1, 1.75), [])
  // On a dense screen, less than this is plainly out of focus.
  const floor = useMemo(() => Math.min(best, Math.max(0.85, (window.devicePixelRatio || 1) * 0.42)), [best])
  const [dpr, setDpr] = useState(best)
  const now = useRef(best)
  /** A resolution that has twice been too much is not tried a third time. */
  const tooMuch = useRef({ at: Infinity, times: 0 })
  const strained = useRef(0)

  const to = useCallback((v: number) => { now.current = v; setDpr(v) }, [])

  const monitor = useMemo<MonitorProps>(() => {
    // Phones saving power are held to thirty frames a second. That is a choice
    // the phone has made, not a struggle, and must not blur the picture.
    const slow = window.matchMedia('(pointer: coarse)').matches ? 26 : 38
    return {
      bounds: () => [slow, 50],
      onDecline: () => {
        if (clock.steps > 1) return // a test renderer, slow by nature
        if (now.current <= floor) {
          strained.current += 1
          if (strained.current === 2) giveUpDetail()
          return
        }
        const t = tooMuch.current
        tooMuch.current = { at: now.current, times: t.at === now.current ? t.times + 1 : 1 }
        to(Math.max(floor, now.current * 0.8))
      },
      onIncline: () => {
        strained.current = 0
        const next = Math.min(best, now.current * 1.25)
        const t = tooMuch.current
        if (next === now.current || (next >= t.at - 0.01 && t.times >= 2)) return
        to(next)
      },
    }
  }, [best, floor, giveUpDetail, to])

  const sharpen = useCallback(() => {
    tooMuch.current = { at: Infinity, times: 0 }
    strained.current = 0
    to(best)
  }, [best, to])

  return { dpr, sharpen, monitor }
}
