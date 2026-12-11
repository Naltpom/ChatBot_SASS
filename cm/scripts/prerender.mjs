// Pré-rendu des pages publiques de cm.chapote.fr, après `vite build` (client) et `vite build --ssr src/prerender.tsx`.
// Sans lui, le HTML servi n'est qu'un <div id="root"> vide : Google et l'import d'URL de la base de connaissances
// du chatbot (api/src/services/kb_service.py, sans JavaScript) ne voient aucun texte.
//   dist/index.html            → « / » (landing)
//   dist/<route>/index.html    → /privacy, /terms, /mentions-legales, /politique-ia, /avis, /fonctionnalites, /vision, /connecteur-mcp, /types-de-publication, /test-accueil, /accueil/result, /test-accueil/result
//   dist/legal/<page>/index.html → pages de confidentialité par réseau (registre src/legal/platform-legal.ts, via LEGAL_META)
//   dist/app.html              → la coquille vide d'origine : repli de nginx pour toutes les autres routes de l'app
// Chaque page : <title>, description, lien canonique, Open Graph, CSS de la page (manifeste de Vite).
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
    // Même titre que l'onglet ouvert par Landing.tsx : le résultat de recherche annonce la page qu'on trouve.
    title: 'Chapote CM · Planifie une fois, publie partout sur tes réseaux sociaux',
    description: 'Chapote CM, l’outil du community manager, gratuit pendant la bêta : planifie une fois tes vidéos, images, textes et épisodes de podcast, ils partent à l’heure choisie sur tous tes comptes. Planning, statistiques et commentaires au même endroit.',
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
    // Texte encore en brouillon : pas dans le sitemap ni dans Google tant qu'il n'est pas validé.
    noindex: true,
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
  '/test-accueil': {
    title: 'Chapote CM · Publie tes vidéos partout, sans tout refaire à la main',
    description: 'Chapote CM programme ton contenu une fois pour tous tes comptes : YouTube, LinkedIn et podcast aujourd’hui, TikTok en brouillon ou en privé pendant son audit, Instagram, Threads et Facebook dès la validation de Meta.',
    // Accueil en essai : hors sitemap et hors Google tant que la landing reste à « / ».
    noindex: true,
  },
  '/accueil/result': {
    title: 'Planificateur de vidéos gratuit en bêta · Chapote CM',
    description: 'Planifie ta vidéo une fois : elle part sur YouTube, LinkedIn et ton podcast, TikTok en brouillon. Gratuit pendant la bêta, fichiers hébergés en France.',
    // Accueil en essai : hors sitemap et hors Google tant que la landing reste à « / ».
    noindex: true,
  },
  '/test-accueil/result': {
    title: 'Chapote CM · Programme tes vidéos YouTube, LinkedIn, TikTok',
    description: 'Programme ta vidéo une fois : elle part à l’heure sur YouTube, LinkedIn et ton podcast, en brouillon sur TikTok. Gratuit pendant la bêta.',
    // Accueil en essai, comme /test-accueil : hors sitemap et hors Google tant que la landing reste à « / ».
    noindex: true,
  },
  '/avis': {
    title: 'Donner mon avis · Chapote CM',
    description: 'Écris à Nathan, le créateur de Chapote CM : tes retours sur la planification de tes contenus sur YouTube, LinkedIn, TikTok et en podcast, et bientôt sur Instagram, Threads et Facebook.',
  },
}

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

function replaceOnce(html, from, to, what) {
  if (!from.test(html)) throw new Error(`prerender : ${what} introuvable dans dist/index.html`)
  return html.replace(from, to)
}

const template = readFileSync(join(dist, 'index.html'), 'utf8')
const manifest = JSON.parse(readFileSync(join(dist, '.vite', 'manifest.json'), 'utf8'))
const { render, PAGES, FAQ, LEGAL_META } = await import(pathToFileURL(join(ssr, 'prerender.js')).href)
const PAGE_META = { ...META, ...LEGAL_META }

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
        // États des réseaux recopiés de src/landing/plateformes-logic.ts : à changer avec lui, sinon les moteurs lisent
        // une promesse que la page ne fait plus.
        featureList: [
          'Planification et publication sur YouTube (vidéos et Shorts), LinkedIn (profil personnel, sans statistiques pour l’instant) et en podcast (flux RSS hébergé par Chapote)',
          'TikTok : vidéos envoyées en brouillon ou en privé tant que l’audit de TikTok est en cours',
          'Instagram, Threads et Facebook : dès que Meta valide l’application',
          'Plusieurs comptes par réseau, un fichier envoyé une seule fois',
          'Types de publication : vidéo, image, texte, carrousel, story, son, sondage, texte long, fil de posts et document, selon ce que chaque réseau accepte',
          'Planning de la semaine avec le statut de chaque publication sur chaque réseau',
          'Statistiques réunies (vues, abonnés, engagement), aujourd’hui pour YouTube',
          'Commentaires réunis et rangés par étiquettes, aujourd’hui pour YouTube, en lecture',
          'Brouillons à valider avant publication, dont les brouillons automatiques d’un dossier Google Drive',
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
  const url = SITE + (route === '/' ? '/' : route)
  const { css, js } = assetsOf(page.src)
  const head = [
    `<link rel="canonical" href="${url}" />`,
    `<meta property="og:type" content="website" />`,
    `<meta property="og:site_name" content="Chapote CM" />`,
    `<meta property="og:title" content="${esc(m.title)}" />`,
    `<meta property="og:description" content="${esc(m.description)}" />`,
    `<meta property="og:url" content="${url}" />`,
    `<meta property="og:locale" content="fr_FR" />`,
    // Image d'aperçu des liens (Instagram, WhatsApp, Slack…) : sans elle, Instagram prend une capture de la page.
    `<meta property="og:image" content="${SITE}/og.jpg" />`,
    `<meta property="og:image:width" content="1200" />`,
    `<meta property="og:image:height" content="630" />`,
    `<meta property="og:image:alt" content="Chapote CM : « Planifie une fois. Publie partout. » À côté, le planning de l’app : une même vidéo publiée sur YouTube, LinkedIn et en podcast, et à terminer dans TikTok." />`,
    `<meta name="twitter:card" content="summary_large_image" />`,
    `<meta name="twitter:image" content="${SITE}/og.jpg" />`,
    `<meta name="twitter:title" content="${esc(m.title)}" />`,
    `<meta name="twitter:description" content="${esc(m.description)}" />`,
    ...(route === '/' ? [homeJsonLd()] : []),
    ...css.map(f => `<link rel="stylesheet" crossorigin href="/${f}" />`),
    `<link rel="modulepreload" crossorigin href="/${js}" />`,
    // Session connue sur l'accueil : la landing pré-rendue reste cachée et l'app s'ouvre.
    `<style>.cm-session [data-prerender="/"]{display:none}</style>`,
    `<script src="/prerender-hint.js"></script>`,
  ].map(x => '    ' + x).join('\n')
  let html = template
  html = replaceOnce(html, /<title>[^<]*<\/title>/, `<title>${esc(m.title)}</title>`, '<title>')
  html = replaceOnce(html, /<meta name="description" content="[^"]*"\s*\/>/, `<meta name="description" content="${esc(m.description)}" />${m.noindex ? '\n    <meta name="robots" content="noindex" />' : ''}`, 'meta description')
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
