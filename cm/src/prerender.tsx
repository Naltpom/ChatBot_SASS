// Pré-rendu des pages publiques au build (scripts/prerender.mjs, `vite build --ssr src/prerender.tsx`).
// Le HTML produit n'est que le contenu initial de <div id="root"> : Google et l'import d'URL de la base de
// connaissances du chatbot (sans JavaScript) lisent ainsi le texte. Rendu : la coque du navigateur (shell.tsx) pour un
// visiteur non connecté, dans la langue de l'adresse (lang-path.ts : anglais sous /en, français ailleurs) ; les effets
// ne tournent pas côté serveur (pas d'appel à l'API, ni de document/window). Dans le navigateur, main.tsx hydrate ce
// HTML quand son premier rendu est le même (hydration.ts).
import { renderToReadableStream } from 'react-dom/server.browser'
import { StaticRouter } from 'react-router-dom/server'
import { SessionProvider } from './lib/session'
import { FAQ } from './apps/accueil/landing/faq'
import { POST_KINDS_PAGE } from './core/socle/post-kinds-page.ts'
import { legalEnPath, legalPath, PLATFORM_LEGAL } from './legal/platform-legal'
import { GUIDE_SECTIONS, guideFaq, guideFile, guideJsonLd, sectionJsonLd, servedIndexes } from './apps/accueil/guides/guides'
import { loadAllPageTexts, PAGES as GUIDE_PAGES, pageText } from './apps/accueil/guides/guide-texts'
import { pathLang } from './lang-path'
export { OG_LOCALE } from './lang-path'
import { followPath, loadEn, t, withLang, type Lang } from './lib/i18n'
import { isSitePage, Shell } from './shell/Shell'
import { loadAllLegalTexts } from './legal/texts'
import { PAGE_PAIRS, publicEntries, sitemapXml } from './public-pages'
import { homeJsonLd, OG_IMAGE_ALT, PAGE_HEADS, SITE } from './public-head'

await Promise.all([loadEn(), loadAllLegalTexts(), loadAllPageTexts()])

const GUIDE_INDEXES = servedIndexes(GUIDE_PAGES)
const ENTRIES = publicEntries(GUIDE_PAGES)

/** Route → page et modules sources (pour retrouver ses CSS et morceaux JS dans le manifeste de Vite) : celui de la
 *  page, et `also`, ceux qu'elle charge à la demande dès son affichage. */
export const PAGES: Record<string, { src: string; also?: string[] }> = {
  '/': { src: 'src/apps/accueil/landing/Home.tsx' },
  '/privacy': { src: 'src/apps/accueil/legal/Legal.tsx' },
  '/terms': { src: 'src/apps/accueil/legal/Legal.tsx' },
  '/mentions-legales': { src: 'src/apps/accueil/legal/LegalNotice.tsx' },
  '/politique-ia': { src: 'src/apps/accueil/legal/AiPolicy.tsx' },
  '/avis': { src: 'src/apps/accueil/landing/Contact.tsx' },
  // Vue « Aujourd'hui » (celle affichée par défaut) : ce qu'un client peut faire maintenant.
  '/fonctionnalites': { src: 'src/apps/accueil/landing/Features.tsx' },
  // Contenu de repli (core/apps/accueil/landing/vision.ts → VISION_DEPART) : le pré-rendu n'appelle pas l'API ; la page la lit ensuite.
  '/vision': { src: 'src/apps/accueil/landing/Vision.tsx' },
  // Liste des outils complète (core/apps/accueil/landing/mcp-tools.ts), lue au build.
  '/connecteur-mcp': { src: 'src/apps/accueil/landing/McpConnector.tsx' },
  // Toutes les plateformes du référentiel (core/apps/content/composer/post-kinds.ts), sans appel à l'API.
  [POST_KINDS_PAGE]: { src: 'src/apps/accueil/landing/PostTypes.tsx' },
  ...Object.fromEntries(PLATFORM_LEGAL.flatMap(p => [legalPath(p.slug), legalEnPath(p.network)].map(path => [path, { src: 'src/apps/accueil/legal/PlatformLegal.tsx' }]))),
  // Guides et pages « alternative » : seulement celles dont le texte existe (apps/accueil/guides/guide-texts.ts).
  ...Object.fromEntries(GUIDE_INDEXES.map(x => [x.path, { src: 'src/apps/accueil/guides/GuidesIndex.tsx' }])),
  ...Object.fromEntries(GUIDE_PAGES.map(p => [p.path, {
    src: 'src/apps/accueil/guides/Guide.tsx',
    also: [`src/apps/accueil/guides/articles/${guideFile(p.guide, p.lang)}?raw`],
  }])),
}
// Versions anglaises des autres pages : même composant, rendu dans la langue de l'adresse.
for (const p of PAGE_PAIRS) if (!PAGES[p.en]) PAGES[p.en] = PAGES[p.fr]

/** En-tête d'une page lu par scripts/prerender.mjs. */
export interface PageHead {
  title: string
  description: string
  lang: Lang
  /** Texte de l'image d'aperçu des liens, dans la langue de la page. */
  imageAlt: string
  ogType?: 'article'
  /** Liens hreflang (adresses relatives au site), les mêmes que dans le plan du site. */
  alternates: { hreflang: string; path: string }[]
  /** Dernière mise à jour (AAAA-MM-JJ), lastmod du plan du site. */
  updated: string
  jsonLd?: object
  /** Questions et réponses déclarées en FAQPage : la page doit les afficher mot pour mot. */
  faq?: (readonly [string, string])[]
}

type Head = Omit<PageHead, 'lang' | 'imageAlt' | 'alternates' | 'updated'>

/** Titre, description et données propres à chaque page, dans la langue `lang` (textes passés par t()). */
function headOf(path: string, lang: Lang): Head | null {
  const fr = PAGE_PAIRS.find(p => p.fr === path || p.en === path)?.fr ?? path
  const legal = PLATFORM_LEGAL.find(p => legalPath(p.slug) === fr)
  if (legal) return { title: `${t(legal.title)} · Chapote CM`, description: t(legal.description) }
  const guide = GUIDE_PAGES.find(p => p.path === path)
  if (guide) {
    const md = pageText(guide) ?? ''
    return {
      title: guide.title, description: guide.description, ogType: 'article',
      jsonLd: guideJsonLd(SITE, guide, md, { home: t('Accueil'), section: GUIDE_SECTIONS[guide.guide.kind][guide.lang].label }),
      faq: guideFaq(md),
    }
  }
  const index = GUIDE_INDEXES.find(x => x.path === path)
  if (index) {
    const s = GUIDE_SECTIONS[index.kind][index.lang]
    return { title: s.title, description: s.description, jsonLd: sectionJsonLd(SITE, index.kind, index.lang, t('Accueil')) }
  }
  const head = PAGE_HEADS[fr]
  if (!head) return null
  if (fr !== '/') return { title: t(head.title), description: t(head.description) }
  const faq = FAQ.map(([q, a]) => [t(q), t(a)] as const)
  return { title: t(head.title), description: t(head.description), faq, jsonLd: homeJsonLd(SITE, lang, t, faq) }
}

/** En-tête de chaque page pré-rendue, avec ses versions et sa date tirées du plan du site (public-pages.ts). */
export const PAGE_META: Record<string, PageHead> = Object.fromEntries(ENTRIES.flatMap(e => withLang(e.lang, () => {
  const head = headOf(e.path, e.lang)
  return head ? [[e.path, { ...head, lang: e.lang, imageAlt: t(OG_IMAGE_ALT), alternates: e.alternates, updated: e.updated }]] : []
})))

/** Plan du site : les pages pré-rendues, écrit dans dist/sitemap.xml. */
export const SITEMAP = sitemapXml(SITE, ENTRIES)
export const SITEMAP_PATHS = ENTRIES.map(e => e.path)


/** Langue d'une page pré-rendue : celle de son adresse, sinon le français. */
export const pageLang = (url: string): Lang => pathLang(url) ?? 'fr'

/** HTML de la page `url` : la coque du navigateur (shell.tsx) pour un visiteur, pages chargées à la demande comprises,
 *  pour que le navigateur reprenne ce HTML tel quel (main.tsx, hydrateRoot). Les pages de l'app lisibles sans compte
 *  (/avis) sont rendues dans leur zone : le navigateur les ouvre sous /app et ne les hydrate pas. */
export async function render(url: string): Promise<string> {
  if (!PAGES[url]) throw new Error(`Pas de pré-rendu pour ${url}`)
  // Langue de la page pour tout le rendu, pages chargées à la demande comprises (rendues après coup) ; la coque la
  // reprend de l'adresse.
  followPath(url)
  let failure: unknown = null
  const stream = await renderToReadableStream(
    <SessionProvider>
      <StaticRouter location={url}><Shell zone={isSitePage(url) ? 'site' : 'app'} /></StaticRouter>
    </SessionProvider>,
    { onError: e => { failure ??= e } },
  )
  await stream.allReady
  const html = await new Response(stream).text()
  if (failure) throw failure
  return html
}
