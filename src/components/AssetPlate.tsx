// FILE: src/components/AssetPlate.tsx
// A garment on its ground. Shows the digital sample at `src`; if there is no
// file, or it fails to load, the plate stays a flat field with the style code
// on it. A broken <img> is never left on the page.

import { useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'

export interface AssetPlateProps {
  /** Tech-pack label, e.g. "A41-S-002 / FRONT". Shown only when there is no picture. */
  label: string
  /** Aspect ratio as a CSS ratio string, e.g. "4/5". Omit to fill the parent. */
  ratio?: string
  /** Surface tone. Omit for a transparent plate on whatever ground holds it. */
  tone?: 'paper' | 'fog' | 'ink'
  /** Tailwind class passthrough for the wrapper (sizing/layout). */
  className?: string
  src?: string
  /** Leave empty where the piece is already named beside the plate. */
  alt?: string
  eager?: boolean
  /** `cover` for opaque close-ups; samples are always contained whole. */
  fit?: 'contain' | 'cover'
  imgStyle?: CSSProperties
}

const SURFACE = { paper: 'bg-paper text-mute', fog: 'bg-fog text-mute', ink: 'bg-ink text-paper/70' } as const

export function AssetPlate({
  label,
  ratio,
  tone,
  className = '',
  src,
  alt = '',
  eager = false,
  fit = 'contain',
  imgStyle,
}: AssetPlateProps) {
  const [failed, setFailed] = useState(false)
  const ref = useRef<HTMLImageElement>(null)

  useEffect(() => {
    // An image can finish failing before React attaches onError.
    const img = ref.current
    setFailed(Boolean(img?.complete && img.naturalWidth === 0 && img.currentSrc))
  }, [src])

  const empty = !src || failed
  return (
    <div
      className={`relative overflow-hidden ${tone ? SURFACE[tone] : ''} ${className}`}
      style={ratio ? { aspectRatio: ratio } : undefined}
    >
      {src && !failed && (
        <img
          ref={ref}
          src={src}
          alt={alt}
          width={1440}
          height={1800}
          loading={eager ? 'eager' : 'lazy'}
          decoding="async"
          onError={() => setFailed(true)}
          className={`absolute inset-0 h-full w-full ${fit === 'cover' ? 'object-cover' : 'object-contain'}`}
          style={imgStyle}
        />
      )}
      {empty && (
        <span className="absolute bottom-3 left-3 font-mono text-[0.72rem]" role="img" aria-label={alt || label}>
          {label}
        </span>
      )}
    </div>
  )
}
