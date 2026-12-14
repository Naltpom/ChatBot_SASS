// Pré-rendu des pages publiques au build (scripts/prerender.mjs, `vite build --ssr src/prerender.tsx`).
// Le HTML produit n'est que le contenu initial de <div id="root"> : Google et l'import d'URL de la base de
// connaissances du chatbot (sans JavaScript) lisent ainsi le texte. Dans le navigateur, main.tsx garde
// createRoot et remplace ce contenu (aucune hydratation). État rendu : visiteur non connecté, dans la langue de
// l'adresse (lang-path.ts : anglais sous /en, français ailleurs) ; les effets ne tournent pas côté serveur (pas
// d'appel à l'API, ni de document/window).
import type { ReactElement } from 'react'
import { renderToString } from 'react-dom/server'
import { Route, Routes } from 'react-router-dom'
import { StaticRouter } from 'react-router-dom/server'
import { SessionProvider } from './session'
import Accueil from './pages/Accueil'
import { FAQ } from './landing/faq'
import Legal from './pages/Legal'
import MentionsLegales from './pages/MentionsLegales'
import AiPolicy from './pages/AiPolicy'
import Contact from './pages/Contact'
import Fonctionnalites from './pages/Fonctionnalites'
import Vision from './pages/Vision'
import ConnecteurMcp from './pages/ConnecteurMcp'
import TypesPublication from './pages/TypesPublication'
import { POST_KINDS_PAGE } from './core/post-kinds-page.ts'
import PlatformLegal from './pages/PlatformLegal'
import { legalEnPath, legalPath, PLATFORM_LEGAL, PLATFORM_LEGAL_EN_ROUTE, PLATFORM_LEGAL_ROUTE } from './legal/platform-legal'
import Guide from './pages/Guide'
import GuidesIndex from './pages/GuidesIndex'
import { GUIDE_SECTIONS, guideFaq, guideFile, guideJsonLd, guideRoute, sectionJsonLd, servedIndexes } from './guides/guides'
import { loadAllPageTexts, PAGES as GUIDE_PAGES, pageText } from './guides/guide-texts'
import { pathLang } from './lang-path'
export { OG_LOCALE } from './lang-path'
import { loadEn, t, withLang, type Lang } from './i18n'
import { loadAllLegalTexts } from './legal/texts'
import { PAGE_PAIRS, publicEntries, sitemapXml } from './public-pages'
import { homeJsonLd, OG_IMAGE_ALT, PAGE_HEADS, SITE } from './public-head'

await Promise.all([loadEn(), loadAllLegalTexts(), loadAllPageTexts()])

const GUIDE_INDEXES = servedIndexes(GUIDE_PAGES)
const ENTRIES = publicEntries(GUIDE_PAGES)

/** Route → page et modules sources (pour retrouver ses CSS et morceaux JS dans le manifeste de Vite) : celui de la
 *  page, et `also`, ceux qu'elle charge à la demande dès son affichage. */
export const PAGES: Record<string, { el: () => ReactElement; src: string; also?: string[] }> = {
  '/': { el: () => <Accueil />, src: 'src/pages/Accueil.tsx' },
  '/privacy': { el: () => <Legal doc="privacy" />, src: 'src/pages/Legal.tsx' },
  '/terms': { el: () => <Legal doc="terms" />, src: 'src/pages/Legal.tsx' },
  '/mentions-legales': { el: () => <MentionsLegales />, src: 'src/pages/MentionsLegales.tsx' },
  '/politique-ia': { el: () => <AiPolicy />, src: 'src/pages/AiPolicy.tsx' },
  '/avis': { el: () => <Contact />, src: 'src/pages/Contact.tsx' },
  // Vue « Aujourd'hui » (celle affichée par défaut) : ce qu'un client peut faire maintenant.
  '/fonctionnalites': { el: () => <Fonctionnalites />, src: 'src/pages/Fonctionnalites.tsx' },
  // Contenu de repli (core/vision.ts → VISION_DEPART) : le pré-rendu n'appelle pas l'API ; la page la lit ensuite.
  '/vision': { el: () => <Vision />, src: 'src/pages/Vision.tsx' },
  // Liste des outils complète (core/mcp-tools.ts), lue au build.
  '/connecteur-mcp': { el: () => <ConnecteurMcp />, src: 'src/pages/ConnecteurMcp.tsx' },
  // Toutes les plateformes du référentiel (core/post-kinds.ts), sans appel à l'API.
  [POST_KINDS_PAGE]: { el: () => <TypesPublication />, src: 'src/pages/TypesPublication.tsx' },
  // La page lit son réseau dans l'adresse (useParams) : rendue sous sa route.
  ...Object.fromEntries(PLATFORM_LEGAL.flatMap(p => [[legalPath(p.slug), {
    el: () => <Routes><Route path={PLATFORM_LEGAL_ROUTE} element={<PlatformLegal />} /></Routes>,
    src: 'src/pages/PlatformLegal.tsx',
  }], [legalEnPath(p.network), {
    el: () => <Routes><Route path={PLATFORM_LEGAL_EN_ROUTE} element={<PlatformLegal route="en" />} /></Routes>,
    src: 'src/pages/PlatformLegal.tsx',
  }]])),
  // Guides et pages « alternative » : seulement celles dont le texte existe (guides/guide-texts.ts).
  ...Object.fromEntries(GUIDE_INDEXES.map(x => [x.path, {
    el: () => <GuidesIndex kind={x.kind} lang={x.lang} />,
    src: 'src/pages/GuidesIndex.tsx',
  }])),
  ...Object.fromEntries(GUIDE_PAGES.map(p => [p.path, {
    el: () => <Routes><Route path={guideRoute(p.guide.kind, p.lang)} element={<Guide kind={p.guide.kind} lang={p.lang} />} /></Routes>,
    src: 'src/pages/Guide.tsx',
    also: [`src/guides/articles/${guideFile(p.guide, p.lang)}?raw`],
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

export function render(url: string): string {
  const page = PAGES[url]
  if (!page) throw new Error(`Pas de pré-rendu pour ${url}`)
  return withLang(pageLang(url), () => renderToString(
    <SessionProvider>
      <StaticRouter location={url}>{page.el()}</StaticRouter>
    </SessionProvider>,
  ))
}
