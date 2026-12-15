// Pré-rendu des pages publiques de cm.chapote.fr, après `vite build` (client) et `vite build --ssr src/prerender.tsx`.
// Sans lui, le HTML servi n'est qu'un <div id="root"> vide : Google et l'import d'URL de la base de connaissances
// du chatbot (api/src/services/kb_service.py, sans JavaScript) ne voient aucun texte.
//   dist/index.html            → « / » (accueil)
//   dist/<route>/index.html    → /privacy, /terms, /mentions-legales, /politique-ia, /avis, /fonctionnalites, /vision, /connecteur-mcp, /types-de-publication
//   dist/legal/<page>/index.html → pages de confidentialité par réseau (registre src/legal/platform-legal.ts)
//   dist/en/…                  → versions anglaises (src/public-pages.ts), dont /en (accueil)
//   dist/guides/…, dist/alternatives/…, dist/en/… → guides, pages « alternative » et leurs index, en français et en
//     anglais (registre src/apps/accueil/guides/guides.ts)
//   dist/sitemap.xml           → plan du site : exactement ces pages, avec leurs versions (hreflang) et leur date
//   dist/app.html              → la coquille vide d'origine, en noindex : repli de nginx pour toutes les autres adresses
// Chaque page : <html lang>, <title>, description, lien canonique, hreflang, Open Graph, JSON-LD, CSS de la page
// (manifeste de Vite) ; en-têtes calculés par src/prerender.tsx (PAGE_META).
// Dans le navigateur, main.tsx reprend ce contenu (hydrateRoot) quand son premier rendu est le même (même page, même
// langue), sinon le remplace (createRoot).
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')
const ssr = join(root, 'dist-ssr')
const SITE = 'https://cm.chapote.fr'

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

function replaceOnce(html, from, to, what) {
  if (!from.test(html)) throw new Error(`prerender : ${what} introuvable dans dist/index.html`)
  return html.replace(from, to)
}

const template = readFileSync(join(dist, 'index.html'), 'utf8')
const manifest = JSON.parse(readFileSync(join(dist, '.vite', 'manifest.json'), 'utf8'))
const { render, PAGES, PAGE_META, SITEMAP, SITEMAP_PATHS, OG_LOCALE } = await import(pathToFileURL(join(ssr, 'prerender.js')).href)

// Plan du site = pages pré-rendues, ni plus ni moins.
const routes = Object.keys(PAGES)
const unlisted = routes.filter(r => !SITEMAP_PATHS.includes(r))
const unrendered = SITEMAP_PATHS.filter(p => !routes.includes(p))
if (unlisted.length || unrendered.length) {
  throw new Error(`prerender : plan du site et pages pré-rendues différents (hors plan : ${unlisted.join(', ') || '—'} ; sans page : ${unrendered.join(', ') || '—'})`)
}

const jsonLdScript = ld => `<script type="application/ld+json">${JSON.stringify(ld).replace(/</g, '\\u003c')}</script>`

/** Texte lu d'un HTML rendu par React : balises retirées, espaces réduits (entités gardées, comme `esc`). Les blocs
 *  rendus depuis le Markdown sont séparés par un saut de ligne : les mots de deux paragraphes ne se collent pas. */
const shownText = html => html.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ')
const escShown = text => esc(text).replace(/'/g, '&#x27;')

/** CSS et morceaux JS des modules d'une page chargée à la demande (et de leurs imports statiques), hors point d'entrée et ses
 *  imports, que index.html charge déjà : tout part en même temps que le point d'entrée, pas après lui. */
const entry = Object.values(manifest).find(c => c.isEntry)
const fromEntry = new Set(entry?.imports ?? [])
function assetsOf(...srcs) {
  const css = new Set(), js = [], seen = new Set()
  const walk = key => {
    const c = manifest[key]
    if (!c || seen.has(key) || c.isEntry || fromEntry.has(key)) return
    seen.add(key)
    for (const f of c.css || []) css.add(f)
    js.push(c.file)
    for (const k of c.imports || []) walk(k)
  }
  for (const src of srcs) {
    if (!manifest[src]?.file) throw new Error(`prerender : ${src} absent du manifeste de Vite`)
    walk(src)
  }
  return { css: [...css], js }
}

// La coquille d'origine, avant d'écraser index.html, en noindex : nginx la sert pour toute adresse sans page
// pré-rendue (app, connexion, inscription, adresse inconnue), qu'un moteur ne doit pas garder. Les pages pré-rendues
// partent de `template`, sans cette balise.
const NOINDEX = '<meta name="robots" content="noindex" />'
writeFileSync(join(dist, 'app.html'), replaceOnce(template, /\s*<\/head>/, `\n    ${NOINDEX}\n  </head>`, '</head>'))

for (const [route, page] of Object.entries(PAGES)) {
  const m = PAGE_META[route]
  if (!m) throw new Error(`prerender : pas de titre pour ${route}`)
  const body = await render(route)
  if (body.length < 500) throw new Error(`prerender : ${route} presque vide (${body.length} caractères)`)
  // La FAQ déclarée en FAQPage doit être celle que la page affiche, mot pour mot.
  const shown = m.faq?.length ? shownText(body) : ''
  const faqMissing = (m.faq ?? []).flat().filter(text => !shown.includes(escShown(text).replace(/\s+/g, ' ')))
  if (faqMissing.length) throw new Error(`prerender : FAQ déclarée mais absente de ${route} : ${faqMissing[0]}`)
  // Le lien /privacy#cookies doit mener à une seule section : celle du texte ou, à défaut, le réglage des cookies.
  const cookieIds = route === '/privacy' ? body.split('id="cookies"').length - 1 : 0
  if (cookieIds > 1) throw new Error(`prerender : /privacy porte ${cookieIds} id="cookies"`)
  const url = SITE + (route === '/' ? '/' : route)
  const { lang, alternates } = m
  const { css, js } = assetsOf(page.src, ...(page.also ?? []))
  const head = [
    `<link rel="canonical" href="${url}" />`,
    ...alternates.map(a => `<link rel="alternate" hreflang="${a.hreflang}" href="${SITE}${a.path}" />`),
    `<meta property="og:type" content="${m.ogType ?? 'website'}" />`,
    `<meta property="og:site_name" content="Chapote CM" />`,
    `<meta property="og:title" content="${esc(m.title)}" />`,
    `<meta property="og:description" content="${esc(m.description)}" />`,
    `<meta property="og:url" content="${url}" />`,
    `<meta property="og:locale" content="${OG_LOCALE[lang]}" />`,
    ...[...new Set(alternates.map(a => a.hreflang).filter(h => h !== lang && h in OG_LOCALE))].map(h => `<meta property="og:locale:alternate" content="${OG_LOCALE[h]}" />`),
    // Image d'aperçu des liens (Instagram, WhatsApp, Slack…) : sans elle, Instagram prend une capture de la page.
    `<meta property="og:image" content="${SITE}/og.jpg" />`,
    `<meta property="og:image:width" content="1200" />`,
    `<meta property="og:image:height" content="630" />`,
    `<meta property="og:image:alt" content="${esc(m.imageAlt)}" />`,
    `<meta name="twitter:card" content="summary_large_image" />`,
    `<meta name="twitter:image" content="${SITE}/og.jpg" />`,
    `<meta name="twitter:title" content="${esc(m.title)}" />`,
    `<meta name="twitter:description" content="${esc(m.description)}" />`,
    ...(m.jsonLd ? [jsonLdScript(m.jsonLd)] : []),
    ...css.map(f => `<link rel="stylesheet" crossorigin href="/${f}" />`),
    ...js.map(f => `<link rel="modulepreload" crossorigin href="/${f}" />`),
    `<script src="/prerender-hint.js"></script>`,
  ].map(x => '    ' + x).join('\n')
  let html = template
  html = replaceOnce(html, /<html lang="[^"]*"/, `<html lang="${lang}"`, '<html lang>')
  html = replaceOnce(html, /<title>[^<]*<\/title>/, `<title>${esc(m.title)}</title>`, '<title>')
  html = replaceOnce(html, /<meta name="description" content="[^"]*"\s*\/>/, `<meta name="description" content="${esc(m.description)}" />`, 'meta description')
  html = replaceOnce(html, /\s*<\/head>/, `\n${head}\n  </head>`, "</head>")
  if (html.includes('name="robots"')) throw new Error(`prerender : ${route} porte une balise robots`)
  html = replaceOnce(html, /<div id="root"><\/div>/, `<div id="root" data-prerender="${route}">${body}</div>`, '<div id="root">')
  const out = route === '/' ? join(dist, 'index.html') : join(dist, route.slice(1), 'index.html')
  mkdirSync(dirname(out), { recursive: true })
  writeFileSync(out, html)
  console.log(`prerender : ${route} → ${out.slice(root.length + 1)} (${Math.round(html.length / 1024)} Kio)`)
}

writeFileSync(join(dist, 'sitemap.xml'), SITEMAP)
console.log(`prerender : plan du site → dist/sitemap.xml (${SITEMAP_PATHS.length} pages)`)

// Le manifeste ne sert qu'ici : pas publié par nginx. Le build SSR non plus.
rmSync(join(dist, '.vite'), { recursive: true, force: true })
rmSync(ssr, { recursive: true, force: true })
