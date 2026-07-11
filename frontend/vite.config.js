import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Proxy /api and /health to the FastAPI backend during development so the
// frontend can call relative paths without hardcoding a host/port, and
// without needing CORS (same-origin from the browser's perspective).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8010',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://localhost:8010',
        changeOrigin: true,
      },
    },
  },
})
