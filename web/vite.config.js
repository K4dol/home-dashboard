import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

// Development: API_TARGET points at the running backend (default: local port 8080)
const target = process.env.API_TARGET ?? 'http://127.0.0.1:8080';

export default defineConfig({
  plugins: [sveltekit()],
  server: {
    proxy: { '/api': { target, ws: true } }
  }
});
