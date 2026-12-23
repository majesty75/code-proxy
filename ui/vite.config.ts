import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  build: { outDir: '../src/harness/web', emptyOutDir: true },
  server: { proxy: { '/api': { target: 'http://127.0.0.1:8737', changeOrigin: true, headers: { origin: 'http://127.0.0.1:8737' } } } },
})
