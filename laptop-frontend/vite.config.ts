import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The app runs on Vite's development server, both in the container (compose sets BACKEND_URL) and
// with `npm run dev` on the laptop, where laptop-backend is published on 8011. It serves the page,
// reloads it when a file in src/ changes, and forwards /api/<path> to laptop-backend/<path>. The
// backend's address is looked up per request, so recreating it needs nothing here.
export default defineConfig({
  plugins: [react()],
  // The unminified build: Vite's dev server can't parse its prepared copy of the minified one.
  // Loaded only with the first chart: prepared at start, or the page would reload at that moment.
  optimizeDeps: { include: ['plotly.js-basic-dist'] },
  server: {
    host: true,
    port: 8012,
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.BACKEND_URL || 'http://localhost:8011',
        rewrite: path => path.replace(/^\/api/, ''),
        // The Host header stays as the browser sent it: laptop-backend builds the authentik
        // callback URL from it.
        changeOrigin: false,
        xfwd: true,
        configure: proxy => {
          proxy.on('error', (_err, _req, res) => {
            // A backend that is down or restarting: say so, as the app shows this text.
            if ('writeHead' in res && !res.headersSent) {
              res.writeHead(502, { 'Content-Type': 'application/json' });
              res.end(JSON.stringify({ detail: 'The server is not reachable right now (it may be restarting).' }));
            }
          });
        },
      },
    },
  },
});
