// Coque du site et de l'app : routes, pages chargées à la demande et état d'affichage (session, langue, zone). Rendue
// par main.tsx dans le navigateur et par prerender.tsx au build (pages publiques, que le navigateur hydrate) : rien ici
// ne s'exécute au chargement du module ni ne lit le navigateur pendant le premier rendu d'une page de la vitrine.
import { Suspense, useEffect, useState, type ReactNode } from 'react'
import { Link, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { LoadError } from '../components/LoadError'
import ChapoteAssistant from '../components/ChapoteAssistant'
import { ConfirmHost } from '../ui/confirm'
import { BrandMark, Skeleton } from '../ui/ui'
import { useSession } from '../lib/session'
import { syncAppearance } from '../lib/palette'
import { enLoaded, followPath, getLang, loadEn, showLang, t } from '../lib/i18n'
import { isNewAccount } from '../lib/onboarding'
import { JOURNEY_PATHS, journeyOfPath, type Journey } from '../lib/journeys'
import { tabTitle } from './nav'
import { isOAuth, PLATFORM_IDS } from '../core/socle/platforms.ts'
import { POST_KINDS_PAGE } from '../core/socle/post-kinds-page.ts'
import { isLegalPath, PLATFORM_LEGAL_EN_ROUTE, PLATFORM_LEGAL_ROUTE } from '../legal/platform-legal'
import { EN_PAGES, frAddress, queryLang } from '../public-pages'
import { GUIDE_KINDS, guideRoute, isGuidePath, sectionPath } from '../apps/accueil/guides/guides'
import { APPS, homeApp, launcherHas, openingApp, pathApp, showLauncher, showPortal } from '../core/socle/apps.ts'
import { useAppsPrefs } from './Launcher'
import { setUser } from '../lib/analytics'
import ConsentBanner from '../components/ConsentBanner'
import { consentWindowAllowed } from '../consent-logic'
import { safeNextPath } from '../lib/next-path'
import { AfterHydration, useIsoLayoutEffect } from '../hydration'
import { zoneExit, type Zone } from '../lib/app-base'
import { lazyPage } from './lazy-page'
import { appRoutes } from './routes'


// Cadre de l'app (menus, comptes, notifications) : jamais chargé par un visiteur des pages publiques. Session connue :
// demandé dès le départ, en même temps que la page, plutôt qu'après elle.
export const loadLayout = () => import('./Layout')
const Layout = lazyPage(loadLayout)
const HomePage = lazyPage(() => import('../apps/accueil/landing/Home'))
const Login = lazyPage(() => import('../apps/accueil/auth/Login'))
const Welcome = lazyPage(() => import('../apps/accueil/auth/Welcome'))
const Register = lazyPage(() => import('../apps/accueil/auth/Register'))
const Forgot = lazyPage(() => import('../apps/accueil/auth/Forgot'))
const ConfirmEmail = lazyPage(() => import('../apps/accueil/auth/ConfirmEmail'))
const Legal = lazyPage(() => import('../apps/accueil/legal/Legal'))
const LegalNoticePage = lazyPage(() => import('../apps/accueil/legal/LegalNotice'))
const PlatformLegal = lazyPage(() => import('../apps/accueil/legal/PlatformLegal'))
// Guide ouvert directement : son texte arrive avec la page, pas après elle.
const Guide = lazyPage(async () => {
  const shownText = typeof window === 'undefined' ? null : import('../apps/accueil/guides/guide-texts').then(g => g.loadTextAt(window.location.pathname))
  const [page] = await Promise.all([import('../apps/accueil/guides/Guide'), shownText])
  return page
})
const GuidesIndex = lazyPage(() => import('../apps/accueil/guides/GuidesIndex'))
const Contact = lazyPage(() => import('../apps/accueil/landing/Contact'))
// Page publique « Fonctionnalités » (pré-rendue) et son pendant technique de l'administration.
const FeaturesPage = lazyPage(() => import('../apps/accueil/landing/Features'))
// Page publique « Notre vision » (pré-rendue, données de l'API) et son édition dans l'administration.
const Vision = lazyPage(() => import('../apps/accueil/landing/Vision'))
// Page publique « Connecteur MCP » (pré-rendue) : le MCP utilisateur expliqué, liste des outils comprise.
const McpConnectorPage = lazyPage(() => import('../apps/accueil/landing/McpConnector'))
const PostTypesPage = lazyPage(() => import('../apps/accueil/landing/PostTypes'))
const AppsPortal = lazyPage(() => import('./AppsPortalPage'))
const AiPolicy = lazyPage(() => import('../apps/accueil/legal/AiPolicy'))
const Promo = lazyPage(() => import('../apps/accueil/promo/Promo'))
const Waitlist = lazyPage(() => import('../apps/accueil/waitlist/Waitlist'))
const Maintenance = lazyPage(() => import('../apps/accueil/maintenance/Maintenance'))
const JourneyClassic = lazyPage(() => import('../apps/accueil/parcours/Classic'))
const JourneySchedule = lazyPage(() => import('../apps/accueil/parcours/Schedule'))
const JourneyDiscussion = lazyPage(() => import('../apps/accueil/parcours/Discussion'))
const JourneyCallback = lazyPage(async () => ({ default: (await import('../apps/accueil/parcours/shared')).JourneyCallback }))

const PUBLIC = ['/', '/connexion', '/inscription', '/mot-de-passe-oublie', '/privacy', '/terms', '/cgv', '/avis', '/politique-ia', '/mentions-legales', '/fonctionnalites', '/vision', '/connecteur-mcp', POST_KINDS_PAGE, '/test-accueil',
  ...Object.values(JOURNEY_PATHS)]
/** Page française d'une adresse anglaise du registre (public-pages.ts), sinon l'adresse elle-même. */
const basePath = (pathname: string) => frAddress(pathname) ?? pathname
const isPublic = (pathname: string) => PUBLIC.includes(basePath(pathname)) || isLegalPath(pathname) || isGuidePath(pathname)
/** Connexion, inscription, mot de passe oublié et avis : publics, mais pages de l'app (l'avis d'une personne
 *  connectée va à l'aide des réglages). */
const APP_AUTH = new Set(['/connexion', '/inscription', '/mot-de-passe-oublie', '/avis'])
/** Pages de la vitrine (racine du site) ; toute autre adresse est une page de l'app (app-base.ts). */
export const isSitePage = (pathname: string) => isPublic(pathname) && !APP_AUTH.has(basePath(pathname))
/** Pages qui posent leur propre titre (et leur version anglaise), avec les pages légales, les guides, /promo et `/` pour
 *  un visiteur. */
const OWN_TITLE = new Set(['/privacy', '/terms', '/cgv', '/mentions-legales', '/fonctionnalites', '/vision', '/connecteur-mcp',
  POST_KINDS_PAGE])
const HINT = 'cm.session'
export const hadSession = () => { try { return localStorage.getItem(HINT) === '1' } catch { return false } }

function Splash() {
  return <div style={{ minHeight: '100dvh', display: 'grid', placeItems: 'center' }} role="status" aria-label={t('Chargement')}><BrandMark size={40} /></div>
}
function PageLoading() {
  return <div className="col" aria-busy="true"><Skeleton h={40} style={{ maxWidth: 260 }} /><div className="kpis"><Skeleton h={104} n={4} /></div><Skeleton h={220} /></div>
}

/** Page protégée sans session : vers la connexion, en gardant la page demandée (et ses paramètres OAuth). */
function ToLogin() {
  const { pathname, search } = useLocation()
  return <Navigate to={`/connexion?suite=${encodeURIComponent(pathname + search)}`} replace />
}

/** Déjà connecté sur /connexion ou /inscription : vers la page demandée (?suite=), sinon l'accueil. /oauth/… est servi
 *  par l'API (autorisation d'un assistant IA), pas par le site : navigation complète. */
function AfterLogin() {
  const to = safeNextPath(new URLSearchParams(useLocation().search).get('suite'))
  const viaApi = to.startsWith('/oauth/')
  useEffect(() => { if (viaApi) window.location.replace(to) }, [viaApi, to])
  return viaApi ? <Splash /> : <Navigate to={to} replace />
}

/** Délai au-delà duquel l'accueil n'attend plus la configuration ni les préférences d'apps : la maison s'ouvre. */
const OPENING_WAIT_MS = 4000

/** Accueil (`/` seulement : un lien direct n'est jamais détourné) : /bienvenue juste après une inscription (une
 *  seule fois), sinon le portail des apps s'il est dû, sinon l'app à l'ouverture ; la maison seule : son accueil,
 *  sans requête de plus. */
function Home() {
  const { config } = useSession()
  const apps = config?.apps
  const { prefs, failed } = useAppsPrefs()
  const [late, setLate] = useState(false)
  useEffect(() => { const id = window.setTimeout(() => setLate(true), OPENING_WAIT_MS); return () => window.clearTimeout(id) }, [])
  if (isNewAccount()) return <Navigate to="/bienvenue" replace />
  const home = APPS[homeApp(apps)].siteHome
  if (!config && !late) return <PageLoading />
  if (!showLauncher(apps) || failed || (!prefs && late)) return <Navigate to={home} replace />
  if (!prefs) return <PageLoading />
  if (showPortal(prefs, apps)) return <Navigate to="/apps" replace />
  return <Navigate to={APPS[openingApp(prefs, apps, 'site')].siteHome} replace />
}

function NotFound() {
  return <div className="col"><h1>{t('Page introuvable')}</h1><Link to="/">{t('Retour à l’accueil')}</Link></div>
}

/** Pages d'une app (app de l'adresse lue dans le registre) : la page si l'app est disponible, sinon l'accueil, qui
 *  ouvre une app disponible. Jamais de redirection sans config lue : l'accueil attend la config, il renverrait ici. */
function AppGate() {
  const { config } = useSession()
  const app = pathApp(useLocation().pathname)
  if (!app) return <Outlet />
  if (!config) return <PageLoading />
  return launcherHas(config.apps, app) ? <Outlet /> : <Navigate to="/" replace />
}

/** Lancement (services/cm_launch.py côté API) : app ouverte, liste d'attente de la bêta, ou maintenance. */
type Mode = 'app' | 'waitlist' | 'maintenance' | 'journey'

export function Shell({ zone }: { zone: Zone }) {
  const { me, ready, launch, launchStatus, sessionError, refresh } = useSession()
  const { pathname, search, hash } = useLocation()
  // Lien vers l'autre zone (vitrine ↔ app) : chargement de l'autre zone, à la même place dans l'historique.
  const exit = zoneExit(zone, pathname, isSitePage)
  const exitTo = exit && `${exit}${search}${hash}`
  useEffect(() => { if (exitTo) window.location.replace(exitTo) }, [exitTo])
  // Avant le rendu des pages : une page à version anglaise s'affiche dans la langue de son adresse.
  const fromQuery = queryLang(pathname, search)
  followPath(pathname, fromQuery)
  useIsoLayoutEffect(showLang, [pathname, fromQuery])
  // Passage d'une page française à une page anglaise : son dictionnaire est chargé avant qu'elle s'affiche.
  // Dictionnaire injoignable : la page s'affiche en français plutôt que de rester sur l'écran de chargement.
  const [enFailed, setEnFailed] = useState(false)
  const [, setEnReady] = useState(false)
  const awaitingEn = getLang() === 'en' && !enLoaded() && !enFailed
  useEffect(() => { if (awaitingEn) loadEn().then(() => setEnReady(true), () => setEnFailed(true)) }, [awaitingEn])
  // Connecté : l'accès donné par l'API (le staff passe la maintenance). Visiteur : l'état public.
  const mode: Mode = me
    ? (launch?.access === 'maintenance' ? 'maintenance' : launch?.access === 'waitlist' ? 'waitlist'
      : launch?.access === 'provisional' ? 'journey' : 'app')
    : (launchStatus?.maintenance ? 'maintenance' : 'app')
  useEffect(() => {
    if (mode !== 'app') return                    // pages de la liste d'attente et de maintenance : leur propre titre
    const base = basePath(pathname)
    if (zone === 'site') return
    if ((base === '/' && !me) || OWN_TITLE.has(base) || pathname.startsWith('/promo') || isLegalPath(pathname) || isGuidePath(pathname)) return
    const title = tabTitle(base)
    document.title = `${title ? t(title) + ' · ' : ''}Chapote CM`
  }, [pathname, me, mode, zone])

  // Mesure d'audience : la personne connectée (id seulement ; le staff n'est pas compté).
  useEffect(() => { if (ready) setUser(me ? { id: me.id, is_superadmin: me.is_superadmin } : null) }, [ready, me?.id, me?.is_superadmin]) // eslint-disable-line react-hooks/exhaustive-deps -- me suivi par id et is_superadmin, seuls champs envoyés : une relecture de la session (objet me neuf) ne renvoie rien à la mesure d'audience

  // Apparence du compte (modifiable sur le site ou dans l'app) : relue à la connexion et au retour sur l'onglet.
  useEffect(() => {
    if (!me) return
    syncAppearance()
    const again = () => { if (document.visibilityState === 'visible') syncAppearance() }
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [me])

  // Session illisible (réseau, panne) : on ne sait pas si elle existe, l'indice reste.
  useEffect(() => {
    if (!ready) return
    try { if (me) localStorage.setItem(HINT, '1'); else if (!sessionError) localStorage.removeItem(HINT) } catch { /* stockage indisponible */ }
  }, [ready, me, sessionError])
  // Vitrine : « Ouvrir l'app » à la place de la connexion (CSS sur html.cm-session, posée avant l'affichage par
  // public/prerender-hint.js), corrigé dès que la session est lue.
  useIsoLayoutEffect(() => {
    document.documentElement.classList.toggle('cm-session', ready && !sessionError ? !!me : hadSession())
  }, [ready, me, sessionError])

  if (exitTo || awaitingEn) return <Splash />

  // La vitrine, et la connexion d'un visiteur sans session connue, s'affichent tout de suite, sans attendre l'API.
  if (!ready && zone === 'app' && (hadSession() || !isPublic(pathname))) return <Splash />
  // Page protégée, ou session connue : un écran d'erreur, jamais la connexion ; page publique d'un visiteur : la page.
  if (sessionError && zone === 'app' && mode !== 'maintenance' && (hadSession() || !isPublic(pathname))) {
    return <main style={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', padding: 16 }}><LoadError onRetry={refresh} /></main>
  }
  // Parcours d'inscription cachés (cm/src/lib/journeys.ts) : même page pour un visiteur, un compte provisoire ou un compte
  // déjà connecté (elle redirige elle-même), sans changer d'arbre quand la session devient provisoire en cours de route.
  const journey = journeyOfPath(pathname)
  // Fenêtre d'accord et assistant : absents du HTML pré-rendu, affichés une fois la page reprise.
  const consent = consentWindowAllowed(pathname, mode === 'maintenance') && <AfterHydration><ConsentBanner /></AfterHydration>
  // Demandes de confirmation (confirmDialog) : leur hôte est monté ici aussi.
  if (journey && mode !== 'maintenance') return <><JourneyPage journey={journey} /><ConfirmHost />{consent}</>
  if (mode === 'journey') return <><JourneyRoutes journey={launch?.journey || 'planifier'} /><ConfirmHost />{consent}</>
  return (
    <>
      {mode === 'app' || (zone === 'site' && mode !== 'maintenance') ? <Pages me={!!me && zone === 'app'} ready={ready} zone={zone} /> : <Closed mode={mode as Exclude<Mode, 'app' | 'journey'>} me={!!me} />}
      {/* Demandes de confirmation (confirmDialog) : une seule fenêtre pour tout le site, liste d'attente comprise. */}
      <ConfirmHost />
      {consent}
      {/* Assistant sur toutes les pages (docs/WIDGET_CM.md), sauf les retours de connexion OAuth et la maintenance.
          Visiteur : chargé après l'affichage, une fois la session connue ; connecté ou session pas encore lue :
          chargé au premier clic. Liste d'attente : mode visiteur.
          Bulle en bas à droite, avec une info-bulle ; jamais par-dessus la barre d'onglets ni une fenêtre. */}
      {mode !== 'maintenance' && !/\/callback$/.test(pathname) && <AfterHydration><ChapoteAssistant loadOn={me || !ready ? 'click' : 'idle'} signedIn={!!me && mode === 'app'} /></AfterHydration>}
    </>
  )
}

/** Page de la vitrine affichée à l'adresse `pathname` (pages pré-rendues), ou null. */
function sitePageAt(pathname: string): { preload: () => Promise<void> } | null {
  const base = basePath(pathname.replace(/\/+$/, '') || '/')
  if (isGuidePath(base)) {
    return GUIDE_KINDS.some(k => sectionPath(k, 'fr') === base || sectionPath(k, 'en') === base) ? GuidesIndex : Guide
  }
  if (isLegalPath(base)) return PlatformLegal
  const pages: Record<string, { preload: () => Promise<void> }> = {
    '/': HomePage, [EN_PAGES.home]: HomePage, '/privacy': Legal, '/terms': Legal, '/mentions-legales': LegalNoticePage,
    '/politique-ia': AiPolicy, '/fonctionnalites': FeaturesPage, '/vision': Vision, '/connecteur-mcp': McpConnectorPage,
    [POST_KINDS_PAGE]: PostTypesPage,
  }
  return pages[base] ?? null
}

/** Charge la page de la vitrine de l'adresse avant l'hydratation ; faux si l'adresse n'en est pas une. */
export async function preloadSitePage(pathname: string): Promise<boolean> {
  const page = sitePageAt(pathname)
  if (!page) return false
  await page.preload()
  return true
}

/** Pages lisibles sans compte dans tous les états du site : connecté ou non, parcours, liste d'attente, maintenance.
 *  Fragment appelé comme une fonction : <Routes> n'accepte que des <Route> ou des fragments. */
function publicRoutes() {
  const page = (element: ReactNode) => <Suspense fallback={<Splash />}>{element}</Suspense>
  return (
    <>
      <Route path="/privacy" element={page(<Legal doc="privacy" />)} />
      <Route path="/terms" element={page(<Legal doc="terms" />)} />
      <Route path="/mentions-legales" element={page(<LegalNoticePage />)} />
      <Route path={PLATFORM_LEGAL_ROUTE} element={page(<PlatformLegal />)} />
      <Route path={EN_PAGES.privacy} element={page(<Legal doc="privacy" />)} />
      <Route path={EN_PAGES.terms} element={page(<Legal doc="terms" />)} />
      <Route path={PLATFORM_LEGAL_EN_ROUTE} element={page(<PlatformLegal route="en" />)} />
      {GUIDE_KINDS.flatMap(kind => (['fr', 'en'] as const).flatMap(lang => [
        <Route key={`${kind}-${lang}`} path={sectionPath(kind, lang)} element={page(<GuidesIndex kind={kind} lang={lang} />)} />,
        <Route key={`${kind}-${lang}-page`} path={guideRoute(kind, lang)} element={page(<Guide kind={kind} lang={lang} />)} />,
      ]))}
      <Route path="/fonctionnalites" element={page(<FeaturesPage />)} />
      <Route path="/vision" element={page(<Vision />)} />
      <Route path="/connecteur-mcp" element={page(<McpConnectorPage />)} />
      <Route path={POST_KINDS_PAGE} element={page(<PostTypesPage />)} />
      <Route path={EN_PAGES.features} element={page(<FeaturesPage />)} />
      <Route path={EN_PAGES.vision} element={page(<Vision />)} />
      <Route path={EN_PAGES.mcp} element={page(<McpConnectorPage />)} />
      <Route path={EN_PAGES.postKinds} element={page(<PostTypesPage />)} />
      <Route path="/test-accueil" element={<Navigate to="/" replace />} />
      <Route path="/confirmer-email" element={page(<ConfirmEmail />)} />
    </>
  )
}

function JourneyPage({ journey }: { journey: Journey }) {
  return (
    <Suspense fallback={<Splash />}>
      {journey === 'classique' ? <JourneyClassic /> : journey === 'planifier' ? <JourneySchedule /> : <JourneyDiscussion />}
    </Suspense>
  )
}

/** Compte provisoire d'un parcours : seulement son parcours, les retours de connexion, la confirmation d'e-mail et les
 *  pages légales ; toute autre adresse ramène au parcours (l'API refuse le reste de toute façon). */
function JourneyRoutes({ journey }: { journey: Journey }) {
  return (
    <Suspense fallback={<Splash />}>
      <Routes>
        {publicRoutes()}
        <Route path="/cgv" element={<Legal doc="sales" />} />
        {PLATFORM_IDS.filter(isOAuth).map(p => <Route key={p} path={`/${p}/callback`} element={<JourneyCallback platform={p} journey={journey} />} />)}
        <Route path="/drive/callback" element={<JourneyCallback platform="drive" journey={journey} />} />
        <Route path="*" element={<Navigate to={JOURNEY_PATHS[journey]} replace />} />
      </Routes>
    </Suspense>
  )
}

/** App fermée : liste d'attente (connecté sans accès) ou maintenance. Les pages légales restent lisibles ;
 *  en maintenance, la connexion reste ouverte pour l'équipe (le staff passe). */
function Closed({ mode, me }: { mode: Exclude<Mode, 'app'>; me: boolean }) {
  return (
    <Suspense fallback={<Splash />}>
      <Routes>
        {publicRoutes()}
        <Route path="/politique-ia" element={<AiPolicy />} />
        <Route path={EN_PAGES.aiPolicy} element={<AiPolicy />} />
        {mode === 'waitlist' && <Route path="/avis" element={<Contact />} />}
        {mode === 'waitlist' && <Route path={EN_PAGES.feedback} element={<Contact />} />}
        {mode === 'maintenance' && !me && <Route path="/connexion" element={<Login />} />}
        {mode === 'maintenance' && !me && <Route path="/mot-de-passe-oublie" element={<Forgot />} />}
        <Route path="*" element={mode === 'waitlist' ? <Waitlist /> : <Maintenance />} />
      </Routes>
    </Suspense>
  )
}

function Pages({ me, ready, zone }: { me: boolean; ready: boolean; zone: Zone }) {
  if (!me) {
    return (
      <Suspense fallback={<Splash />}>
      <Routes>
        {publicRoutes()}
        <Route path="/" element={zone === 'site' ? <HomePage /> : <Navigate to="/connexion" replace />} />
        <Route path={EN_PAGES.home} element={<HomePage />} />
        <Route path="/connexion" element={<Login />} />
        <Route path="/inscription" element={<Register />} />
        {/* Liens des e-mails d'équipe communs à chapote.fr (email_service : /register). */}
        <Route path="/register" element={<Navigate to="/inscription" replace />} />
        <Route path="/mot-de-passe-oublie" element={<Forgot />} />
        <Route path="/cgv" element={<Legal doc="sales" />} />
        <Route path="/politique-ia" element={<AiPolicy />} />
        <Route path={EN_PAGES.aiPolicy} element={<AiPolicy />} />
        <Route path="/avis" element={<Contact />} />
        <Route path={EN_PAGES.feedback} element={<Contact />} />
        <Route path="*" element={ready ? <ToLogin /> : <Splash />} />
      </Routes>
      </Suspense>
    )
  }
  return (
    <Routes>
      <Route path="/connexion" element={<AfterLogin />} />
      <Route path="/inscription" element={<AfterLogin />} />
      <Route path="/mot-de-passe-oublie" element={<Navigate to="/" replace />} />
      {publicRoutes()}
      <Route path="/cgv" element={<Suspense fallback={<Splash />}><Legal doc="sales" /></Suspense>} />
      <Route path="/politique-ia" element={<Suspense fallback={<Splash />}><AiPolicy /></Suspense>} />
      <Route path={EN_PAGES.aiPolicy} element={<Suspense fallback={<Splash />}><AiPolicy /></Suspense>} />
      {/* Accueil anglais d'une personne connectée : l'app, comme sur `/`, dans la langue de son réglage. */}
      <Route path={EN_PAGES.home} element={<Navigate to="/" replace />} />
      {/* Plan de lancement (réservé au superadmin, contrôlé dans la page ; noindex). */}
      <Route path="/promo/*" element={<Suspense fallback={<Splash />}><Promo /></Suspense>} />
      <Route path="/bienvenue" element={<Suspense fallback={<Splash />}><Welcome /></Suspense>} />
      <Route path="/apps" element={<Suspense fallback={<Splash />}><AppsPortal /></Suspense>} />
      <Route element={<Suspense fallback={<Splash />}><Layout fallback={<PageLoading />} /></Suspense>}>
        <Route path="/" element={<Home />} />
        {appRoutes(<AppGate />)}
        <Route path="/avis" element={<Navigate to="/reglages/aide?avis=1" replace />} />
        <Route path={EN_PAGES.feedback} element={<Navigate to="/reglages/aide?avis=1" replace />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
