import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  // A touch screen keeps :hover on whatever was tapped last, which leaves buttons
  // looking chosen. hover: only applies where there is a pointer to hover with.
  future: { hoverOnlyWhenSupported: true },
  theme: {
    // Set on the theme, not under `extend`: the system has no round corners and
    // no shadows, so every rounded-* and shadow-* utility resolves to nothing.
    borderRadius: {
      none: '0', DEFAULT: '0', sm: '0', md: '0', lg: '0', xl: '0', xl2: '0', '2xl': '0', '3xl': '0', full: '0',
    },
    boxShadow: { none: 'none', lift: 'none' },
    extend: {
      colors: {
        // White, ink, one cobalt. Role names are stable across the codebase.
        accent: '#4d6bfe',
        // The cobalt that carries white text and full-bleed grounds.
        'accent-deep': '#3a56e0',
        // The same hue on dark grounds, where the base falls under 4.5:1.
        'accent-light': '#8ea0ff',
        paper: '#ffffff',
        'paper-2': '#f7f8fa',
        // Flat ground behind dark cloth.
        fog: '#e6e8ec',
        ink: '#0b0d12',
        mute: '#5b5f68',
        hair: '#d3d7dd',
        // Errors and the one "last piece" mark. 5.9:1 on white.
        signal: '#c4212b',
        'dark-bg': '#0b0d12',
        'dark-card': '#14171f',
      },
      fontFamily: {
        // One family. The width axis (62% to 125%) does the work a second face would.
        sans: ['"Archivo Variable"', 'system-ui', 'Helvetica Neue', 'Arial', 'sans-serif'],
        display: ['"Archivo Variable"', 'system-ui', 'sans-serif'],
        // Product codes only.
        mono: ['"JetBrains Mono Variable"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
        jp: ['"Noto Serif JP"', 'serif'],
      },
    },
  },
  plugins: [],
} satisfies Config
