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
      // Drie pagina's: het interne ACE Portaal, het leveranciersportaal (/leveren) en de gsm-app
      // voor de vertegenwoordigers (/vertegenwoordiger).
      input: {
        main: resolve(import.meta.dirname, 'index.html'),
        leveren: resolve(import.meta.dirname, 'leveren.html'),
        vertegenwoordiger: resolve(import.meta.dirname, 'vertegenwoordiger.html'),
      },
    },
  },
})
