// FILE: src/components/Guard.tsx
// Keeps a fault in one part of the field from taking the rest with it.

import { Component } from 'react'
import type { ReactNode } from 'react'

interface GuardProps {
  fallback: ReactNode
  onBreak?: () => void
  children: ReactNode
}

export class Guard extends Component<GuardProps, { broken: boolean }> {
  state = { broken: false }
  static getDerivedStateFromError() {
    return { broken: true }
  }
  componentDidCatch() {
    this.props.onBreak?.()
  }
  render() {
    return this.state.broken ? this.props.fallback : this.props.children
  }
}
