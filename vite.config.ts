import { defineConfig } from 'vite'
import type { Plugin } from 'vite'
import react from '@vitejs/plugin-react'

/** A share picture needs a full address. Netlify gives the site's own at build
 *  time; anywhere else the path alone has to do. */
const siteAddress = (): Plugin => ({
  name: 'site-address',
  transformIndexHtml: html => html.split('%SITE%').join(process.env.URL ?? ''),
})

export default defineConfig({
  plugins: [react(), siteAddress()],
  optimizeDeps: {
    include: ['three', '@react-three/fiber', '@react-three/drei'],
  },
  build: {
    target: 'esnext',
  },
})
