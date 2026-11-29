import { defineConfig } from 'vite';

export default defineConfig({
  base: './',
  build: {
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 1800,
    sourcemap: false,
  },
  server: {
    host: '0.0.0.0',
  },
});