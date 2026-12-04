import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vitest/config';

// During development the interface runs on the Vite server and the API elsewhere;
// the proxy keeps the browser on a single origin, exactly as in production.
const apiTarget = process.env.GLAISE_API ?? 'http://localhost:8080';

export default defineConfig({
  plugins: [
    sveltekit({
      // Single-page mode: every route is served by index.html, so the control plane
      // only has to serve a folder of static files.
      adapter: adapter({ fallback: 'index.html' })
    })
  ],
  server: {
    proxy: { '/api': { target: apiTarget, changeOrigin: true } }
  },
  test: {
    include: ['src/**/*.test.ts']
  }
});
