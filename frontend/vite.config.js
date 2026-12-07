import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['icons/apple-touch-icon.png', 'favicon.svg'],
      manifest: {
        name: 'TechPark Hunter',
        short_name: 'Hunter',
        description: 'İş ilanlarını incele, başvuru akışını yönet.',
        lang: 'tr',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        orientation: 'portrait',
        background_color: '#f3f8f7',
        theme_color: '#0f766e',
        icons: [
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png' },
          { src: '/icons/maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      workbox: {
        // Çevrimdışı kabuk: derlenen dosyalar önbelleğe alınır, API asla önbelleğe alınmaz.
        globPatterns: ['**/*.{js,css,html,svg,png,woff2}'],
        navigateFallback: '/index.html',
        // Aynı kökende servis edilince backend yolları (API, MCP, OAuth) SPA kabuğuna düşmemeli.
        navigateFallbackDenylist: [
          /^\/api(\/|$)/,
          /^\/mcp(\/|$)/,
          /^\/mcp-auth(\/|$)/,
          /^\/authorize(\/|$|\?)/,
          /^\/token(\/|$)/,
          /^\/register(\/|$)/,
          /^\/revoke(\/|$)/,
          /^\/\.well-known\//,
          /^\/health(\/|$)/,
          /^\/docs(\/|$)/,
          /^\/redoc(\/|$)/,
          /^\/openapi\.json$/,
        ],
        importScripts: ['push-sw.js'],
        cleanupOutdatedCaches: true,
      },
    }),
  ],
  server: { proxy: { '/api': 'http://localhost:8000' } },
});
