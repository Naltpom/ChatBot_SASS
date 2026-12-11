// Pré-rendu des pages publiques au build (scripts/prerender.mjs, `vite build --ssr src/prerender.tsx`).
// Le HTML produit n'est que le contenu initial de <div id="root"> : Google et l'import d'URL de la base de
// connaissances du chatbot (sans JavaScript) lisent ainsi le texte. Dans le navigateur, main.tsx garde
// createRoot et remplace ce contenu (aucune hydratation). État rendu : visiteur non connecté, en français ;
// les effets ne tournent pas côté serveur (pas d'appel à l'API, ni de document/window).
import type { ReactElement } from 'react'
import { renderToString } from 'react-dom/server'
import { Route, Routes } from 'react-router-dom'
import { StaticRouter } from 'react-router-dom/server'
import { SessionProvider } from './session'
import Landing from './pages/Landing'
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
import TestAccueil from './pages/TestAccueil'
import LandingResultPage from './pages/LandingResultPage'
import TestAccueilResult from './pages/TestAccueilResult'
import PlatformLegal from './pages/PlatformLegal'
import { legalPath, PLATFORM_LEGAL, PLATFORM_LEGAL_ROUTE } from './legal/platform-legal'

/** Route → page et module source (pour retrouver ses CSS dans le manifeste de Vite). */
export const PAGES: Record<string, { el: () => ReactElement; src: string }> = {
  '/': { el: () => <Landing />, src: 'src/pages/Landing.tsx' },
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
  '/test-accueil': { el: () => <TestAccueil />, src: 'src/pages/TestAccueil.tsx' },
  '/accueil/result': { el: () => <LandingResultPage />, src: 'src/pages/LandingResultPage.tsx' },
  '/test-accueil/result': { el: () => <TestAccueilResult />, src: 'src/pages/TestAccueilResult.tsx' },
  // La page lit son réseau dans l'adresse (useParams) : rendue sous sa route.
  ...Object.fromEntries(PLATFORM_LEGAL.map(p => [legalPath(p.slug), {
    el: () => <Routes><Route path={PLATFORM_LEGAL_ROUTE} element={<PlatformLegal />} /></Routes>,
    src: 'src/pages/PlatformLegal.tsx',
  }])),
}

/** Titre et description des pages de réseau, lus dans le registre par scripts/prerender.mjs. */
export const LEGAL_META: Record<string, { title: string; description: string }> = Object.fromEntries(
  PLATFORM_LEGAL.map(p => [legalPath(p.slug), { title: `${p.title} · Chapote CM`, description: p.description }]),
)

export function render(url: string): string {
  const page = PAGES[url]
  if (!page) throw new Error(`Pas de pré-rendu pour ${url}`)
  return renderToString(
    <SessionProvider>
      <StaticRouter location={url}>{page.el()}</StaticRouter>
    </SessionProvider>,
  )
}
