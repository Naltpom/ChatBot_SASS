import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { headingLine } from './src/apps/accueil/guides/heading-line.ts'

/** `article.md?h1` : la ligne du titre H1 seulement (src/apps/accueil/guides/guide-texts.ts), pas tout le texte. */
const guideHeadings: Plugin = {
  name: 'cm-guide-h1',
  enforce: 'pre',
  load(id) {
    const [file, query = ''] = id.split('?', 2)
    if (!file.endsWith('.md') || !new URLSearchParams(query).has('h1')) return null
    return `export default ${JSON.stringify(headingLine(readFileSync(file, 'utf8')))}`
  },
}

// En dev, /api/* part vers l'API locale (même origine qu'en production, où le nginx
// du conteneur `cm` relaie /api/cm/, /api/tiktok/, /api/youtube/ et /api/auth/ vers `api`).
// `npm run build` fait aussi un build SSR (src/prerender.tsx → dist-ssr/) pour pré-rendre les pages
// publiques (scripts/prerender.mjs) ; le manifeste du build client lui donne les CSS de chaque page.
// __CM_BUILD__ : date du build, affichée comme version du site (Réglages → Aide et à propos).
export default defineConfig(({ isSsrBuild }) => ({
  plugins: [react(), guideHeadings],
  define: { __CM_BUILD__: JSON.stringify(new Date().toISOString().slice(0, 10)) },
  server: { port: 3003, proxy: { '/api': 'http://localhost:8001', '/podcast/': 'http://localhost:8001' } },
  build: isSsrBuild
    ? { target: 'node18', outDir: 'dist-ssr', emptyOutDir: true }
    : {
        target: 'es2020',
        cssCodeSplit: true,
        manifest: true,
        rollupOptions: {
          output: {
            // React et le routeur changent rarement : un fichier à part, gardé en cache d'un déploiement à l'autre.
            manualChunks: { react: ['react', 'react-dom', 'react-router-dom'] },
          },
        },
      },
}))
