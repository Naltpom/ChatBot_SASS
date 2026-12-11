// Pré-rendu des pages publiques de cm.chapote.fr, après `vite build` (client) et `vite build --ssr src/prerender.tsx`.
// Sans lui, le HTML servi n'est qu'un <div id="root"> vide : Google et l'import d'URL de la base de connaissances
// du chatbot (api/src/services/kb_service.py, sans JavaScript) ne voient aucun texte.
//   dist/index.html            → « / » (accueil)
//   dist/<route>/index.html    → /privacy, /terms, /mentions-legales, /politique-ia, /avis, /fonctionnalites, /vision, /connecteur-mcp, /types-de-publication
//   dist/legal/<page>/index.html → pages de confidentialité par réseau (registre src/legal/platform-legal.ts, via LEGAL_META)
//   dist/guides/…, dist/alternatives/…, dist/en/… → guides, pages « alternative » et leurs index, en français et en
//     anglais (registre src/guides/guides.ts, via GUIDE_META : langue, hreflang, JSON-LD, FAQ déclarée)
//   dist/app.html              → la coquille vide d'origine : repli de nginx pour toutes les autres routes de l'app
// Chaque page : <html lang>, <title>, description, lien canonique, Open Graph, CSS de la page (manifeste de Vite).
// Dans le navigateur, main.tsx (createRoot) remplace ce contenu : le comportement de l'app ne change pas.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')
const ssr = join(root, 'dist-ssr')
const SITE = 'https://cm.chapote.fr'

const META = {
  '/': {
    // Même titre que l'onglet ouvert par Accueil.tsx : le résultat de recherche annonce la page qu'on trouve.
    title: 'Chapote CM · Programme ton contenu sur tous tes réseaux',
    description: 'Programme ton contenu une fois, il part à l’heure sur YouTube, Instagram, Threads, Facebook, LinkedIn, TikTok et ton podcast. Gratuit pendant la bêta.',
  },
  '/privacy': {
    title: 'Politique de confidentialité · Chapote CM',
    description: 'Données traitées par Chapote CM (cm.chapote.fr), conformément au RGPD : comptes YouTube, LinkedIn, TikTok, Instagram, Threads et Facebook, émissions de podcast, fichiers stockés en France (OVHcloud), Google Drive facultatif, durées de conservation et tes droits.',
  },
  '/terms': {
    title: 'Conditions d’utilisation · Chapote CM',
    description: 'Conditions d’utilisation de Chapote CM (cm.chapote.fr), l’outil de Chapote pour programmer et publier tes contenus : sur YouTube, LinkedIn et en podcast aujourd’hui, sur TikTok en brouillon ou en privé pendant son audit, sur Instagram, Threads et Facebook dès la validation de Meta.',
  },
  '/mentions-legales': {
    title: 'Mentions légales · Chapote CM',
    description: 'Mentions légales de Chapote CM (cm.chapote.fr) : éditeur Nathan Provost, contact, directeur de la publication et hébergement.',
  },
  '/politique-ia': {
    title: 'Politique IA · Chapote CM',
    description: 'Comment l’Assistant Chapote CM utilise l’intelligence artificielle : données envoyées, prestataire, conservation et vos choix.',
  },
  '/fonctionnalites': {
    title: 'Fonctionnalités de Chapote CM : TikTok, YouTube, Instagram, Threads et Facebook',
    description: 'Ce que Chapote CM sait publier, réseau par réseau : vidéos, images, stories, commentaires, statistiques. Ce qui est disponible aujourd’hui, ce qui arrive, et le comparatif daté avec 11 outils de programmation.',
  },
  '/vision': {
    title: 'Notre vision : les réseaux qui arrivent sur Chapote CM',
    description: 'Podcasts, Pinterest, LinkedIn, X, Snapchat, Telegram, Discord, Bluesky… Les réseaux que Chapote CM veut ajouter, dans notre ordre de priorité, sans date promise.',
  },
  '/connecteur-mcp': {
    title: 'Connecteur MCP de Chapote CM : votre assistant IA branché sur vos réseaux',
    description: 'Branchez Claude, ChatGPT, Perplexity, Mistral, VS Code, Cursor ou Claude Code sur votre compte Chapote CM : planning, statistiques, commentaires. Comment le connecter, la liste complète des actions et la sécurité (OAuth, révocation).',
  },
  '/types-de-publication': {
    title: 'Types de publication de Chapote CM : formats, durées et tailles par réseau',
    description: 'Types de publication et leurs règles sur TikTok, YouTube, Instagram, Threads, Facebook, LinkedIn et en podcast : formats, durées, tailles, nombre d’éléments.',
  },
  '/avis': {
    title: 'Donner mon avis · Chapote CM',
    description: 'Écris à Nathan, le créateur de Chapote CM : tes retours sur la planification de tes contenus sur YouTube, Instagram, Threads, Facebook, LinkedIn, TikTok et en podcast.',
  },
}

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

function replaceOnce(html, from, to, what) {
  if (!from.test(html)) throw new Error(`prerender : ${what} introuvable dans dist/index.html`)
  return html.replace(from, to)
}

const template = readFileSync(join(dist, 'index.html'), 'utf8')
const manifest = JSON.parse(readFileSync(join(dist, '.vite', 'manifest.json'), 'utf8'))
const { render, PAGES, FAQ, LEGAL_META, GUIDE_META, pageLang, OG_LOCALE } = await import(pathToFileURL(join(ssr, 'prerender.js')).href)
const PAGE_META = { ...META, ...LEGAL_META, ...GUIDE_META }

// Données structurées de l'accueil (Google, moteurs IA). Rien d'inventé : pas d'avis ni de note (aggregateRating)
// tant qu'il n'y en a pas de réels. Comptes officiels et fiches d'annuaires : "sameAs" (à compléter : fiche Google Play, AlternativeTo une fois validée).
function homeJsonLd() {
  const ld = {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'WebSite', '@id': `${SITE}/#website`, url: `${SITE}/`, name: 'Chapote CM', alternateName: 'Chapote Content Manager', inLanguage: 'fr-FR', publisher: { '@id': 'https://chapote.fr/#organization' } },
      { '@type': 'Organization', '@id': 'https://chapote.fr/#organization', name: 'Chapote', url: 'https://chapote.fr/', logo: 'https://chapote.fr/brand/logo-horizontal.svg', email: 'contact@chapote.fr',
        sameAs: ['https://www.linkedin.com/company/chapote'] },
      {
        '@type': 'SoftwareApplication', '@id': `${SITE}/#software`, name: 'Chapote CM', alternateName: ['Chapote Content Manager', 'Chapote Community Manager'],
        url: `${SITE}/`, applicationCategory: 'BusinessApplication', applicationSubCategory: 'Planificateur de réseaux sociaux', operatingSystem: 'Web', inLanguage: ['fr-FR', 'en'],
        publisher: { '@id': 'https://chapote.fr/#organization' },
        description: META['/'].description,
        // États des réseaux recopiés de la vue bêta de src/landing/plateformes-logic.ts : à changer avec elle, sinon les
        // moteurs lisent une promesse que la page ne fait plus.
        featureList: [
          'Planification et publication sur YouTube (vidéos et Shorts), Instagram, Threads, Facebook, LinkedIn (profil personnel, sans statistiques pour l’instant) et en podcast (flux RSS hébergé par Chapote)',
          'TikTok : la vidéo arrive dans l’app TikTok, en brouillon ou publiée en privé, et tu valides la publication',
          'Plusieurs comptes par réseau, un fichier envoyé une seule fois',
          'Types de publication : vidéo, image, texte, carrousel, story, son, sondage, texte long, fil de posts et document, selon ce que chaque réseau accepte',
          'Planning de la semaine avec le statut de chaque publication sur chaque réseau',
          'Statistiques réunies (vues, abonnés, engagement) : YouTube, Instagram, Threads, Facebook et écoutes du podcast',
          'Commentaires de YouTube, Instagram, Threads et Facebook réunis dans une seule liste, avec réponse et étiquettes',
          'Brouillons : rien ne part tant que tu ne les as pas programmés',
          'Stockage des fichiers inclus, hébergé en France (OVHcloud)',
          'Groupes de comptes et partage en équipe (Admin, Peut publier, Lecture seule)',
          'Connecteur MCP pour brancher un assistant IA (Claude, ChatGPT, Mistral…) sur son compte',
          'Quatre apps sous un seul compte : Content Manager et Community Manager incluses, Clip Maker sur invitation, Chain Maker réservée à l’équipe Chapote',
          'Connexion officielle à chaque réseau, sans mot de passe confié',
        ],
        image: `${SITE}/logo-800.png`,
        sameAs: [
          'https://www.youtube.com/@chapotecm',
          'https://www.instagram.com/chapote.cm/',
          'https://www.tiktok.com/@chapote.cm',
          'https://x.com/chapotecm',
          'https://www.g2.com/products/chapote-cm/reviews',
        ],
        offers: { '@type': 'Offer', price: '0', priceCurrency: 'EUR', availability: 'https://schema.org/InStock' },
      },
      { '@type': 'FAQPage', '@id': `${SITE}/#faq`, mainEntity: FAQ.map(([name, text]) => ({ '@type': 'Question', name, acceptedAnswer: { '@type': 'Answer', text } })) },
    ],
  }
  return `<script type="application/ld+json">${JSON.stringify(ld).replace(/</g, '\\u003c')}</script>`
}

const jsonLdScript = ld => `<script type="application/ld+json">${JSON.stringify(ld).replace(/</g, '\\u003c')}</script>`

/** Texte lu d'un HTML rendu par React : balises retirées, espaces réduits (entités gardées, comme `esc`). Les blocs
 *  rendus depuis le Markdown sont séparés par un saut de ligne : les mots de deux paragraphes ne se collent pas. */
const shownText = html => html.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ')
const escShown = text => esc(text).replace(/'/g, '&#x27;')

/** CSS et morceau JS d'une page chargée à la demande (et de ses imports statiques), hors point d'entrée. */
function assetsOf(src) {
  const css = new Set(), seen = new Set()
  const walk = key => {
    const c = manifest[key]
    if (!c || seen.has(key) || c.isEntry) return
    seen.add(key)
    for (const f of c.css || []) css.add(f)
    for (const k of c.imports || []) walk(k)
  }
  walk(src)
  const file = manifest[src]?.file
  if (!file) throw new Error(`prerender : ${src} absent du manifeste de Vite`)
  return { css: [...css], js: file }
}

// La coquille d'origine, avant d'écraser index.html.
writeFileSync(join(dist, 'app.html'), template)

for (const [route, page] of Object.entries(PAGES)) {
  const m = PAGE_META[route]
  if (!m) throw new Error(`prerender : pas de titre pour ${route}`)
  const body = render(route)
  if (body.length < 500) throw new Error(`prerender : ${route} presque vide (${body.length} caractères)`)
  // La FAQ déclarée en FAQPage doit être celle que la page affiche, mot pour mot.
  const notShown = route === '/' ? FAQ.flat().filter(text => !body.includes(esc(text).replace(/'/g, '&#x27;'))) : []
  if (notShown.length) throw new Error(`prerender : FAQ déclarée mais absente de « / » : ${notShown[0]}`)
  const shown = m.faq?.length ? shownText(body) : ''
  const faqMissing = (m.faq ?? []).flat().filter(text => !shown.includes(escShown(text).replace(/\s+/g, ' ')))
  if (faqMissing.length) throw new Error(`prerender : FAQ déclarée mais absente de ${route} : ${faqMissing[0]}`)
  // Le lien /privacy#cookies doit mener à une seule section : celle du texte ou, à défaut, le réglage des cookies.
  const cookieIds = route === '/privacy' ? body.split('id="cookies"').length - 1 : 0
  if (cookieIds > 1) throw new Error(`prerender : /privacy porte ${cookieIds} id="cookies"`)
  const url = SITE + (route === '/' ? '/' : route)
  const lang = m.lang ?? pageLang(route)
  const alternates = m.alternates ?? []
  const { css, js } = assetsOf(page.src)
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
    `<meta property="og:image:alt" content="Chapote CM : « Tu postes encore ton contenu à la main sur chaque réseau ? » À côté, un téléphone et ses notifications, une corvée par réseau : YouTube, Podcast, Instagram et TikTok." />`,
    `<meta name="twitter:card" content="summary_large_image" />`,
    `<meta name="twitter:image" content="${SITE}/og.jpg" />`,
    `<meta name="twitter:title" content="${esc(m.title)}" />`,
    `<meta name="twitter:description" content="${esc(m.description)}" />`,
    ...(route === '/' ? [homeJsonLd()] : []),
    ...(m.jsonLd ? [jsonLdScript(m.jsonLd)] : []),
    ...css.map(f => `<link rel="stylesheet" crossorigin href="/${f}" />`),
    `<link rel="modulepreload" crossorigin href="/${js}" />`,
    // Session connue sur l'accueil : la landing pré-rendue reste cachée et l'app s'ouvre.
    `<style>.cm-session [data-prerender="/"]{display:none}</style>`,
    `<script src="/prerender-hint.js"></script>`,
  ].map(x => '    ' + x).join('\n')
  let html = template
  html = replaceOnce(html, /<html lang="[^"]*"/, `<html lang="${lang}"`, '<html lang>')
  html = replaceOnce(html, /<title>[^<]*<\/title>/, `<title>${esc(m.title)}</title>`, '<title>')
  html = replaceOnce(html, /<meta name="description" content="[^"]*"\s*\/>/, `<meta name="description" content="${esc(m.description)}" />`, 'meta description')
  html = replaceOnce(html, /\s*<\/head>/, `\n${head}\n  </head>`, "</head>")
  html = replaceOnce(html, /<div id="root"><\/div>/, `<div id="root"><div data-prerender="${route}">${body}</div></div>`, '<div id="root">')
  const out = route === '/' ? join(dist, 'index.html') : join(dist, route.slice(1), 'index.html')
  mkdirSync(dirname(out), { recursive: true })
  writeFileSync(out, html)
  console.log(`prerender : ${route} → ${out.slice(root.length + 1)} (${Math.round(html.length / 1024)} Kio)`)
}

// Le manifeste ne sert qu'ici : pas publié par nginx. Le build SSR non plus.
rmSync(join(dist, '.vite'), { recursive: true, force: true })
rmSync(ssr, { recursive: true, force: true })
