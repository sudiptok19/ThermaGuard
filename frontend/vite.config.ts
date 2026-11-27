import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.THERMAGUARD_BACKEND ?? 'http://localhost:8000'

// Dev proxy: the dashboard calls /api and /ws on its own origin; Vite forwards them to
// FastAPI, so the HttpOnly session cookie is same-origin and no CORS is needed.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, './src') } },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: backend, changeOrigin: true },
      '/ws': { target: backend.replace(/^http/, 'ws'), ws: true },
    },
  },
})
