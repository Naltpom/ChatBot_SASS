// Coque du site et de l'app : routes, pages chargées à la demande et état d'affichage (session, langue, zone). Rendue
// par main.tsx dans le navigateur et par prerender.tsx au build (pages publiques, que le navigateur hydrate) : rien ici
// ne s'exécute au chargement du module ni ne lit le navigateur pendant le premier rendu d'une page de la vitrine.
import { lazy, Suspense, useEffect, useState, type ComponentType, type ReactNode } from 'react'
import { Link, Navigate, Outlet, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { LoadError } from './components/LoadError'
import ChapoteAssistant from './components/ChapoteAssistant'
import { ConfirmHost } from './components/confirm'
import { BrandMark, Skeleton } from './components/ui'
import { useSession } from './session'
import { syncAppearance } from './palette'
import { enLoaded, followPath, getLang, loadEn, showLang, t } from './i18n'
import { SECTIONS } from './pages/settings/sections'
import { aiSettingsWebPath } from './core/ai-settings.ts'
import { isNewAccount } from './onboarding'
import { JOURNEY_PATHS, journeyOfPath, type Journey } from './parcours'
import { clipMakerPath, podcastShowPath } from './nav'
import { isOAuth, PLATFORM_IDS } from './core/platforms.ts'
import { POST_KINDS_PAGE } from './core/post-kinds-page.ts'
import { isLegalPath, PLATFORM_LEGAL_EN_ROUTE, PLATFORM_LEGAL_ROUTE } from './legal/platform-legal'
import { EN_PAGES, frAddress, queryLang } from './public-pages'
import { GUIDE_KINDS, guideRoute, isGuidePath, sectionPath } from './guides/guides'
import { APPS, homeApp, launcherHas, openingApp, pathApp, showLauncher, showPortal } from './core/apps.ts'
import { useAppsPrefs } from './components/Launcher'
import { setUser } from './analytics'
import ConsentBanner from './components/ConsentBanner'
import { consentWindowAllowed } from './consent-logic'
import { safeNextPath } from './next-path'
import { AfterHydration, endHydration, useAfterHydration, useIsoLayoutEffect } from './hydration'
import { zoneExit, type Zone } from './app-base'


// Une page = un morceau de JavaScript chargé à la demande : la landing ne charge pas l'app,
// l'app ne charge pas la landing.
// Après une mise en ligne, les anciens morceaux de l'appli n'existent plus : une page ouverte avant
// ne peut plus charger un écran (écran blanc). On recharge alors la page, une fois, sur la nouvelle version.
const RELOAD_KEY = 'cm.reloaded-for-update'
type Page<P> = ComponentType<P> & { preload: () => Promise<void> }
function lazyPage<P extends object>(load: () => Promise<{ default: ComponentType<P> }>): Page<P> {
  const Lazy = lazy(async () => {
    try {
      const mod = await load()
      try { sessionStorage.removeItem(RELOAD_KEY) } catch { /* stockage indisponible */ }
      return mod
    } catch (e) {
      let already = false
      try { already = sessionStorage.getItem(RELOAD_KEY) === '1'; sessionStorage.setItem(RELOAD_KEY, '1') } catch { /* idem */ }
      if (!already && typeof window !== 'undefined') {
        window.location.reload()
        return new Promise<{ default: ComponentType<P> }>(() => {})   // la page se recharge
      }
      throw e
    }
  }) as unknown as ComponentType<P>
  // Page chargée avant le premier rendu (hydratation, main.tsx) : rendue sans suspension, sinon une mise à jour de la
  // session pendant l'hydratation ferait redessiner la page. Choix figé au montage : pas de remontage ensuite.
  let preloaded: ComponentType<P> | null = null
  function Page(props: P) {
    const [Ready] = useState(() => preloaded)
    // Page hydratée : fin de l'hydratation (réglages réels), puis un nouveau rendu de la page avec eux.
    useIsoLayoutEffect(() => { if (Ready) endHydration() }, [Ready])
    useAfterHydration(() => true, false)
    return Ready ? <Ready {...props} /> : <Lazy {...props} />
  }
  Page.preload = async () => { preloaded = (await load()).default }
  return Page
}

// Cadre de l'app (menus, comptes, notifications) : jamais chargé par un visiteur des pages publiques. Session connue :
// demandé dès le départ, en même temps que la page, plutôt qu'après elle.
export const loadLayout = () => import('./components/Layout')
const Layout = lazyPage(loadLayout)
const Accueil = lazyPage(() => import('./pages/Accueil'))
const Login = lazyPage(() => import('./pages/auth/Login'))
const Welcome = lazyPage(() => import('./pages/Welcome'))
const Register = lazyPage(() => import('./pages/auth/Register'))
const Forgot = lazyPage(() => import('./pages/auth/Forgot'))
const ConfirmEmail = lazyPage(() => import('./pages/auth/ConfirmEmail'))
const Planning = lazyPage(() => import('./pages/Planning'))
const Composer = lazyPage(() => import('./pages/Composer'))
const OpenDraft = lazyPage(async () => ({ default: (await import('./pages/DraftLink')).OpenDraft }))
const LaunchDraft = lazyPage(async () => ({ default: (await import('./pages/DraftLink')).LaunchDraft }))
const Stats = lazyPage(() => import('./pages/Stats'))
const Videos = lazyPage(() => import('./pages/Videos'))
const Accounts = lazyPage(() => import('./pages/Accounts'))
const Library = lazyPage(() => import('./pages/Library'))
const People = lazyPage(() => import('./pages/People'))
const Drafts = lazyPage(() => import('./pages/Drafts'))
const Comments = lazyPage(() => import('./pages/Comments'))
const Etiquettes = lazyPage(() => import('./pages/Etiquettes'))
const VideoSheet = lazyPage(() => import('./pages/VideoSheet'))
const Callback = lazyPage(() => import('./pages/Callback'))
const DriveCallback = lazyPage(() => import('./pages/DriveCallback'))
const TwitchCallback = lazyPage(() => import('./pages/TwitchCallback'))
const Legal = lazyPage(() => import('./pages/Legal'))
const MentionsLegales = lazyPage(() => import('./pages/MentionsLegales'))
const PlatformLegal = lazyPage(() => import('./pages/PlatformLegal'))
// Guide ouvert directement : son texte arrive avec la page, pas après elle.
const Guide = lazyPage(async () => {
  const shownText = typeof window === 'undefined' ? null : import('./guides/guide-texts').then(g => g.loadTextAt(window.location.pathname))
  const [page] = await Promise.all([import('./pages/Guide'), shownText])
  return page
})
const GuidesIndex = lazyPage(() => import('./pages/GuidesIndex'))
const Contact = lazyPage(() => import('./pages/Contact'))
// Page publique « Fonctionnalités » (pré-rendue) et son pendant technique de l'administration.
const Fonctionnalites = lazyPage(() => import('./pages/Fonctionnalites'))
// Page publique « Notre vision » (pré-rendue, données de l'API) et son édition dans l'administration.
const Vision = lazyPage(() => import('./pages/Vision'))
// Page publique « Connecteur MCP » (pré-rendue) : le MCP utilisateur expliqué, liste des outils comprise.
const ConnecteurMcp = lazyPage(() => import('./pages/ConnecteurMcp'))
const TypesPublication = lazyPage(() => import('./pages/TypesPublication'))
const Settings = lazyPage(() => import('./pages/Settings'))
const SettingsHome = lazyPage(async () => ({ default: (await import('./pages/Settings')).SettingsHome }))
const Account = lazyPage(() => import('./pages/settings/Account'))
const Preferences = lazyPage(() => import('./pages/settings/Preferences'))
const NotificationSettings = lazyPage(() => import('./pages/settings/Notifications'))
const Security = lazyPage(() => import('./pages/settings/Security'))
const StorageSettings = lazyPage(() => import('./pages/settings/Storage'))
const AiSettings = lazyPage(() => import('./pages/settings/AiSettings'))
const Help = lazyPage(() => import('./pages/settings/Help'))
const AppsSettings = lazyPage(() => import('./pages/settings/AppsSettingsPage'))
const AppsPortal = lazyPage(() => import('./pages/AppsPortalPage'))
const ChainRules = lazyPage(() => import('./pages/chain/RulesPage'))
const ChainRule = lazyPage(() => import('./pages/chain/RulePage'))
const ChainEditor = lazyPage(() => import('./pages/chain/RuleEditorPage'))
const AiPolicy = lazyPage(() => import('./pages/AiPolicy'))
const Promo = lazyPage(() => import('./pages/Promo'))
const WhatsNew = lazyPage(() => import('./pages/WhatsNew'))
const Admin = lazyPage(() => import('./pages/admin/Admin'))
const AdminHome = lazyPage(async () => ({ default: (await import('./pages/admin/Admin')).AdminHome }))
const AdminNotifications = lazyPage(() => import('./pages/admin/Notifications'))
const AdminDiffusion = lazyPage(() => import('./pages/admin/Diffusion'))
const AdminLegal = lazyPage(() => import('./pages/admin/Legal'))
const AdminNews = lazyPage(() => import('./pages/admin/News'))
const AdminStories = lazyPage(() => import('./pages/admin/Stories'))
const Waitlist = lazyPage(() => import('./pages/Waitlist'))
const Maintenance = lazyPage(() => import('./pages/Maintenance'))
const AdminBeta = lazyPage(() => import('./pages/admin/Beta'))
const AdminUsers = lazyPage(() => import('./pages/admin/Users'))
const AdminUserProfile = lazyPage(() => import('./pages/admin/UserProfile'))
const AdminQuotas = lazyPage(() => import('./pages/admin/Quotas'))
const AdminRgpd = lazyPage(() => import('./pages/admin/Rgpd'))
const AdminFonctionnalites = lazyPage(() => import('./pages/admin/Fonctionnalites'))
const AdminVision = lazyPage(() => import('./pages/admin/Vision'))
const AdminChain = lazyPage(() => import('./pages/admin/Chain'))
// Clip Maker : pages à part (src/protocut/), pour qui a l'app Clip (`apps.clip` de /config).
const ClipMaker = lazyPage(() => import('./protocut/ProtoCut'))
const ClipMakerJob = lazyPage(() => import('./protocut/ProtoCutJob'))
// Re-vérification par le second facteur quand l'API de Proto Cut la demande, comme dans l'administration.
const ClipGate = lazyPage(async () => ({ default: (await import('./pages/admin/shared')).AdminGate }))
const ChainTemplatesCatalog = lazyPage(() => import('./pages/chain/TemplatesCatalogPage'))
const JourneyClassique = lazyPage(() => import('./pages/parcours/Classique'))
const JourneyPlanifier = lazyPage(() => import('./pages/parcours/Planifier'))
const JourneyDiscussion = lazyPage(() => import('./pages/parcours/Discussion'))
const JourneyCallback = lazyPage(async () => ({ default: (await import('./pages/parcours/shared')).JourneyCallback }))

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

const CLIP_ROOT = APPS.clip.siteHome

const TITLES: Record<string, string> = {
  '/': 'Planning', '/reglages': 'Réglages', '/planning': 'Planning', '/stats': 'Statistiques', '/videos': 'Vidéos', '/comptes': 'Mes réseaux', '/bibliotheque': 'Bibliothèque', '/partage': 'Partage', '/a-valider': 'Brouillons', '/brouillons': 'Brouillons', '/commentaires': 'Commentaires', '/commentaires/etiquettes': 'Étiquettes',
  ...Object.fromEntries(SECTIONS.map(s => [`/reglages/${s.id}`, s.label])), '/politique-ia': 'Politique IA',
  '/nouvelle': 'Nouvelle publication', '/connexion': 'Connexion', '/inscription': 'Créer un compte', '/bienvenue': 'Bienvenue',
  '/mot-de-passe-oublie': 'Mot de passe oublié', '/confirmer-email': 'Confirmer mon adresse e-mail', '/avis': 'Donner mon avis', '/admin/utilisateurs': 'Utilisateurs', '/admin/utilisateurs/attente': 'Liste d’attente',
  '/admin/quotas': 'Quotas des comptes',
  '/admin/fonctionnalites': 'Fonctionnalités par plateforme', '/admin/vision': 'Notre vision', '/admin/automates': 'Catalogue des automates',
  '/admin/chain': 'Chain Maker : briques et plans', '/admin/chain/plans': 'Plans de Chain Maker',
  '/apps': 'Tes apps', '/chain': 'Chain Maker', '/chain/new': 'Nouvelle automatisation', [CLIP_ROOT]: 'Clip Maker',
}

/** Page protégée sans session : vers la connexion, en gardant la page demandée (et ses paramètres OAuth). */
function ToLogin() {
  const { pathname, search } = useLocation()
  return <Navigate to={`/connexion?suite=${encodeURIComponent(pathname + search)}`} replace />
}

/** Lien vers une émission (/podcasts/<id>) : sa fiche dans Mes réseaux. */
function PodcastShowRedirect() {
  return <Navigate to={podcastShowPath(useParams().id)} replace />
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

/** Clip Maker : cadre de l'administration et re-vérification par le second facteur quand l'API la demande. */
function ClipFrame() {
  return <ClipGate><div className="admin"><Outlet /></div></ClipGate>
}

/** /admin/proto-cut[/<id>] : la même page sous /clip-maker. */
function ClipMakerRedirect() {
  const { pathname, search, hash } = useLocation()
  return <Navigate to={clipMakerPath(pathname, search, hash)} replace />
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
    document.title = `${TITLES[base] ? t(TITLES[base]) + ' · ' : ''}Chapote CM`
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
  // Parcours d'inscription cachés (cm/src/parcours.ts) : même page pour un visiteur, un compte provisoire ou un compte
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
    '/': Accueil, [EN_PAGES.home]: Accueil, '/privacy': Legal, '/terms': Legal, '/mentions-legales': MentionsLegales,
    '/politique-ia': AiPolicy, '/fonctionnalites': Fonctionnalites, '/vision': Vision, '/connecteur-mcp': ConnecteurMcp,
    [POST_KINDS_PAGE]: TypesPublication,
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
      <Route path="/mentions-legales" element={page(<MentionsLegales />)} />
      <Route path={PLATFORM_LEGAL_ROUTE} element={page(<PlatformLegal />)} />
      <Route path={EN_PAGES.privacy} element={page(<Legal doc="privacy" />)} />
      <Route path={EN_PAGES.terms} element={page(<Legal doc="terms" />)} />
      <Route path={PLATFORM_LEGAL_EN_ROUTE} element={page(<PlatformLegal route="en" />)} />
      {GUIDE_KINDS.flatMap(kind => (['fr', 'en'] as const).flatMap(lang => [
        <Route key={`${kind}-${lang}`} path={sectionPath(kind, lang)} element={page(<GuidesIndex kind={kind} lang={lang} />)} />,
        <Route key={`${kind}-${lang}-page`} path={guideRoute(kind, lang)} element={page(<Guide kind={kind} lang={lang} />)} />,
      ]))}
      <Route path="/fonctionnalites" element={page(<Fonctionnalites />)} />
      <Route path="/vision" element={page(<Vision />)} />
      <Route path="/connecteur-mcp" element={page(<ConnecteurMcp />)} />
      <Route path={POST_KINDS_PAGE} element={page(<TypesPublication />)} />
      <Route path={EN_PAGES.features} element={page(<Fonctionnalites />)} />
      <Route path={EN_PAGES.vision} element={page(<Vision />)} />
      <Route path={EN_PAGES.mcp} element={page(<ConnecteurMcp />)} />
      <Route path={EN_PAGES.postKinds} element={page(<TypesPublication />)} />
      <Route path="/test-accueil" element={<Navigate to="/" replace />} />
      <Route path="/confirmer-email" element={page(<ConfirmEmail />)} />
    </>
  )
}

function JourneyPage({ journey }: { journey: Journey }) {
  return (
    <Suspense fallback={<Splash />}>
      {journey === 'classique' ? <JourneyClassique /> : journey === 'planifier' ? <JourneyPlanifier /> : <JourneyDiscussion />}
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
        <Route path="/" element={zone === 'site' ? <Accueil /> : <Navigate to="/connexion" replace />} />
        <Route path={EN_PAGES.home} element={<Accueil />} />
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
        <Route element={<AppGate />}>
          <Route path="/planning" element={<Planning />} />
          <Route path="/nouvelle" element={<Composer />} />
          <Route path="/brouillon/:id" element={<OpenDraft />} />
          <Route path="/brouillon/:id/lancer" element={<LaunchDraft />} />
          <Route path="/stats" element={<Stats />} />
          <Route path="/videos" element={<Videos />} />
          <Route path="/videos/:id" element={<VideoSheet />} />
          <Route path="/brouillons" element={<Drafts />} />
          <Route path="/commentaires" element={<Comments />} />
          <Route path="/commentaires/etiquettes" element={<Etiquettes />} />
          <Route path="/chain" element={<ChainRules />} />
          <Route path="/chain/:id" element={<ChainRule />} />
          <Route path="/chain/new" element={<ChainEditor />} />
          <Route path="/chain/:id/edit" element={<ChainEditor />} />
          <Route element={<ClipFrame />}>
            <Route path={CLIP_ROOT} element={<ClipMaker />} />
            <Route path={`${CLIP_ROOT}/:id`} element={<ClipMakerJob />} />
          </Route>
        </Route>
        {/* Réglages : sommaire et rubriques (pages/Settings.tsx). */}
        <Route path="/reglages" element={<Settings />}>
          <Route index element={<SettingsHome />} />
          <Route path="compte" element={<Account />} />
          <Route path="preferences" element={<Preferences />} />
          <Route path="apps" element={<AppsSettings />} />
          <Route path="notifications" element={<NotificationSettings />} />
          <Route path="securite" element={<Security />} />
          <Route path="stockage" element={<StorageSettings />} />
          <Route path="ia" element={<AiSettings />} />
          <Route path="assistant-ia" element={<Navigate to={aiSettingsWebPath('chatbot')} replace />} />
          <Route path="connexions-ia" element={<Navigate to={aiSettingsWebPath('mcp')} replace />} />
          <Route path="aide" element={<Help />} />
          <Route path="*" element={<Navigate to="/reglages" replace />} />
        </Route>
        <Route path="/comptes" element={<Accounts />} />
        <Route path="/accounts" element={<Navigate to="/comptes" replace />} />
        <Route path="/bibliotheque" element={<Library />} />
        <Route path="/partage" element={<People />} />
        <Route path="/invitations" element={<Navigate to="/partage" replace />} />
        <Route path="/personnes" element={<Navigate to="/partage" replace />} />
        <Route path="/podcasts" element={<Navigate to="/comptes" replace />} />
        <Route path="/podcasts/:id" element={<PodcastShowRedirect />} />
        <Route path="/stats/podcasts" element={<Navigate to="/stats" replace />} />
        <Route path="/a-valider" element={<Navigate to="/brouillons" replace />} />
        <Route path="/quoi-de-neuf" element={<WhatsNew />} />
        <Route path="/admin/proto-cut" element={<ClipMakerRedirect />} />
        <Route path="/admin/proto-cut/:id" element={<ClipMakerRedirect />} />
        <Route path="/admin" element={<Admin />}>
          <Route index element={<AdminHome />} />
          <Route path="diffusion" element={<AdminDiffusion />} />
          <Route path="notifications" element={<AdminNotifications />} />
          <Route path="legal/:kind?" element={<AdminLegal />} />
          <Route path="nouveautes/:id?" element={<AdminNews />} />
          <Route path="utilisateurs" element={<AdminUsers />} />
          <Route path="utilisateurs/attente" element={<AdminBeta />} />
          <Route path="utilisateurs/:id" element={<AdminUserProfile />} />
          <Route path="quotas" element={<AdminQuotas />} />
          <Route path="beta" element={<Navigate to="/admin/utilisateurs/attente" replace />} />
          <Route path="user-stories/:id?" element={<AdminStories />} />
          <Route path="rgpd" element={<AdminRgpd />} />
          <Route path="fonctionnalites" element={<AdminFonctionnalites />} />
          <Route path="vision" element={<AdminVision />} />
          <Route path="automates" element={<ChainTemplatesCatalog />} />
          <Route path="chain" element={<AdminChain />} />
          <Route path="chain/plans" element={<AdminChain tab="plans" />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Route>
        <Route path="/equipe" element={<Navigate to="/partage" replace />} />
        <Route path="/register" element={<Navigate to="/partage" replace />} />
        <Route path="/avis" element={<Navigate to="/reglages/aide?avis=1" replace />} />
        <Route path={EN_PAGES.feedback} element={<Navigate to="/reglages/aide?avis=1" replace />} />
        {PLATFORM_IDS.filter(isOAuth).map(p => <Route key={p} path={`/${p}/callback`} element={<Callback platform={p} />} />)}
        <Route path="/drive/callback" element={<DriveCallback />} />
        <Route path="/twitch/callback" element={<TwitchCallback />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
