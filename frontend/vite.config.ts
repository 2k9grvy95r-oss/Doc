import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://localhost:8000' },
  },
  build: {
    rollupOptions: {
      // Twee pagina's: het interne ACE Portaal en het leveranciersportaal (/leveren).
      input: {
        main: resolve(import.meta.dirname, 'index.html'),
        leveren: resolve(import.meta.dirname, 'leveren.html'),
      },
    },
  },
})
