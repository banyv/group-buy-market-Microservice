import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/mall-api': {
        target: 'http://127.0.0.1:8080',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/mall-api/, ''),
      },
      '/market-api': {
        target: 'http://127.0.0.1:8091',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/market-api/, ''),
      },
      '/agent-health': {
        target: 'http://127.0.0.1:8808',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/agent-health/, ''),
      },
    },
  },
})
