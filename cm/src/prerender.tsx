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
export { FAQ } from './landing/faq'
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
import { legalPath, PLATFORM_LEGAL, PLATFORM_LEGAL_ROUTE } from './legal/platform-legal'
import Guide from './pages/Guide'
import GuidesIndex from './pages/GuidesIndex'
import { GUIDE_SECTIONS, guideFaq, guideJsonLd, guideRoute, pageAlternates, sectionJsonLd, servedIndexes } from './guides/guides'
import { PAGES as GUIDE_PAGES, pageText } from './guides/guide-texts'
import { pathLang } from './lang-path'
export { OG_LOCALE } from './lang-path'
import { t, withLang, type Lang } from './i18n'

const SITE = 'https://cm.chapote.fr'
const GUIDE_INDEXES = servedIndexes(GUIDE_PAGES)

/** Route → page et module source (pour retrouver ses CSS dans le manifeste de Vite). */
export const PAGES: Record<string, { el: () => ReactElement; src: string }> = {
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
  ...Object.fromEntries(PLATFORM_LEGAL.map(p => [legalPath(p.slug), {
    el: () => <Routes><Route path={PLATFORM_LEGAL_ROUTE} element={<PlatformLegal />} /></Routes>,
    src: 'src/pages/PlatformLegal.tsx',
  }])),
  // Guides et pages « alternative » : seulement celles dont le texte existe (guides/guide-texts.ts).
  ...Object.fromEntries(GUIDE_INDEXES.map(x => [x.path, {
    el: () => <GuidesIndex kind={x.kind} lang={x.lang} />,
    src: 'src/pages/GuidesIndex.tsx',
  }])),
  ...Object.fromEntries(GUIDE_PAGES.map(p => [p.path, {
    el: () => <Routes><Route path={guideRoute(p.guide.kind, p.lang)} element={<Guide kind={p.guide.kind} lang={p.lang} />} /></Routes>,
    src: 'src/pages/Guide.tsx',
  }])),
}

/** Titre et description des pages de réseau, lus dans le registre par scripts/prerender.mjs. */
export const LEGAL_META: Record<string, { title: string; description: string }> = Object.fromEntries(
  PLATFORM_LEGAL.map(p => [legalPath(p.slug), { title: `${p.title} · Chapote CM`, description: p.description }]),
)

/** En-tête d'une page lu par scripts/prerender.mjs, en plus du titre et de la description. */
export interface PageHead {
  title: string
  description: string
  lang: Lang
  ogType?: 'article'
  /** Liens hreflang (adresses relatives au site). */
  alternates?: { hreflang: string; path: string }[]
  jsonLd?: object
  /** Questions et réponses déclarées en FAQPage : la page doit les afficher mot pour mot. */
  faq?: [string, string][]
}

/** Guides, pages « alternative » et leurs index, en français et en anglais. */
export const GUIDE_META: Record<string, PageHead> = Object.fromEntries([
  ...GUIDE_PAGES.map(p => withLang(p.lang, () => {
    const md = pageText(p)
    const head: PageHead = {
      title: p.title, description: p.description, lang: p.lang, ogType: 'article', alternates: pageAlternates(p),
      jsonLd: guideJsonLd(SITE, p, md, { home: t('Accueil'), section: GUIDE_SECTIONS[p.guide.kind][p.lang].label }),
      faq: guideFaq(md),
    }
    return [p.path, head]
  })),
  ...GUIDE_INDEXES.map(x => withLang(x.lang, () => {
    const s = GUIDE_SECTIONS[x.kind][x.lang]
    const head: PageHead = {
      title: s.title, description: s.description, lang: x.lang, alternates: x.alternates,
      jsonLd: sectionJsonLd(SITE, x.kind, x.lang, t('Accueil')),
    }
    return [x.path, head]
  })),
])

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
