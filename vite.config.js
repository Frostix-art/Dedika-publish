import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// El backend Flask sirve lo compilado desde static_dist (ver server.py).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: 'static_dist',
    emptyOutDir: true,
  },
  server: {
    host: '0.0.0.0',
    port: 3000,
    proxy: {
      '/api': 'http://localhost:8000',
      '/media': 'http://localhost:8000',
    },
  },
})
