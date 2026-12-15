// Mesure d'audience de l'app (PostHog, serveur UE), comme le site (cm/src/lib/analytics.ts) : mêmes noms d'événements,
// pour le bilan quotidien de la routine. Anonyme et sans rien écrire sur l'appareil, donc sans consentement à demander :
// - persistance en mémoire (un nouvel anonyme à chaque ouverture de l'app), pas d'identify, pas de profil de personne ;
// - pas de capture automatique des touches, pas de film des sessions, pas de suivi des erreurs ni des notifications
//   par PostHog ; seulement l'ouverture, la mise en arrière-plan et le retour dans l'app (captureAppLifecycleEvents) ;
// - jamais de texte saisi, d'e-mail, de pseudo, de nom ni de jeton dans les propriétés ; chemins sans identifiant.
// Clé du projet : extra.posthogKey (app.config.js, variable de build EXPO_PUBLIC_POSTHOG_KEY). Sans clé, rien ne part.
// Rien en développement (__DEV__), ni dans la version web de démonstration, sauf EXPO_PUBLIC_POSTHOG_DEV=1 ; le staff
// (accès « staff » de la bêta) n'est pas compté, comme sur le site, sauf avec ce même réglage.
// Tout appel est protégé : la mesure ne doit jamais gêner l'app. Règles pures : analytics-logic.ts.
import * as Application from 'expo-application'
import Constants from 'expo-constants'
import { Platform } from 'react-native'
import type { PostHog } from 'posthog-react-native'
import { cleanPath, connectedSince, isApiFailure, makeThrottle, shortReason } from './analytics-logic'
import { isPreviewBuild } from './session-logic'
export { screenName, shortReason } from './analytics-logic'

type Props = Record<string, string | number | boolean | null | string[]>

const extra = (Constants.expoConfig?.extra || {}) as { posthogKey?: string | null; posthogDev?: string | null }
const KEY = String(extra.posthogKey || '').trim()
const FORCE = String(extra.posthogDev || '') === '1'
const HOST = 'https://eu.i.posthog.com'

let ph: PostHog | null = null
let staff = false

const isDemo = () => !!(globalThis as { __CM_DEMO__?: unknown }).__CM_DEMO__
// Préversion jamais comptée, même si une mise à jour lui apporte la clé de production.
const allowed = () => !!KEY && !isPreviewBuild(Application.applicationId) && (FORCE || (!__DEV__ && Platform.OS !== 'web' && !isDemo()))

/** Au démarrage de l'app (layout racine) : PostHog anonyme, en mémoire. */
export function initAnalytics() {
  if (ph || !allowed()) return
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- posthog-react-native chargé seulement si allowed() permet la mesure : ni sur le web, ni en développement, ni en démo, sauf forçage posthogDev
    const { PostHog: PH } = require('posthog-react-native') as typeof import('posthog-react-native')
    ph = new PH(KEY, {
      host: HOST,
      persistence: 'memory',
      personProfiles: 'never',
      captureAppLifecycleEvents: true,
      enableSessionReplay: false,
      errorTracking: { autocapture: false },
      capturePushNotificationOpened: false,
      capturePushNotificationSubscriptions: false,
      preloadFeatureFlags: false,
      sendFeatureFlagEvent: false,
      setDefaultPersonProperties: false,
      disableSurveys: true,
    })
    const version = Application.nativeApplicationVersion ?? Constants.expoConfig?.version ?? null
    ph.register({ plateforme: 'app', site: 'cm', os: Platform.OS, version_app: version }).catch(() => {})
  } catch {
    ph = null
  }
}

/** Un événement (noms communs au site et à l'app). Jamais de texte saisi, d'e-mail, de pseudo ni de nom. */
export function track(evenement: string, proprietes?: Props) {
  if (!ph) return
  try { ph.capture(evenement, proprietes) } catch { /* la mesure ne doit jamais gêner l'app */ }
}

/** Un écran ($screen), nom sans identifiant (« /post/:id »). */
export function ecran(nom: string, proprietes?: Props) {
  if (!ph) return
  try { ph.screen(nom, proprietes).catch(() => {}) } catch { /* rien */ }
}

/** Staff de la bêta : pas compté (comme sur le site), sauf EXPO_PUBLIC_POSTHOG_DEV=1. */
export function setStaff(isStaff: boolean) {
  const next = isStaff && !FORCE
  if (next === staff) return
  staff = next
  if (!ph) return
  try { (next ? ph.optOut() : ph.optIn()).catch(() => {}) } catch { /* rien */ }
}

// --- Connexion à l'app et inscription ---------------------------------------------------------------------------
// Méthode de la dernière connexion de cette ouverture de l'app : l'inscription par Google ou Apple se termine à l'étape
// « Vos informations » (le serveur ne dit pas à l'app qu'un compte vient d'être créé).
let lastMethod: string | null = null
let signupCounted = false

export function connexion(methode: string, proprietes?: Props) {
  lastMethod = methode
  track('connexion', { methode, ...proprietes })
}
export function inscription(methode: string) {
  lastMethod = methode
  signupCounted = true
  track('inscription_terminee', { methode })
}
/** Étape « Vos informations » enregistrée juste après une connexion (compte créé par Google, par exemple). */
export function inscriptionInfos() {
  if (signupCounted || !lastMethod) return
  inscription(lastMethod)
}

// --- Connexion d'un réseau social --------------------------------------------------------------------------------
// Début : demande de l'adresse d'autorisation. Fin : échange du code dans l'app (Android), ou compte apparu dans une
// liste de comptes relue après le retour du navigateur (iPhone, Pages Facebook : la connexion se termine sur le site).
const pending = new Map<string, number>()
const PENDING_MS = 30 * 60_000

export function connexionDebut(plateforme: string, proprietes?: Props) {
  pending.set(plateforme, Date.now())
  track('compte_connexion_debut', { plateforme, ...proprietes })
}
export function connexionEchec(plateforme: string, raison: unknown) {
  pending.delete(plateforme)
  track('compte_connexion_echec', { plateforme, raison: typeof raison === 'string' ? raison.slice(0, 40) : shortReason(raison) })
}
export function compteConnecte(plateforme: string) {
  pending.delete(plateforme)
  track('compte_connecte', { plateforme })
}
/** Liste de comptes relue : un compte de la plateforme en cours de connexion, connecté depuis, termine la connexion. */
export function comptesVus(list: readonly { platform: string; connected_at?: string | null }[] | null | undefined) {
  if (!pending.size || !list) return
  try {
    const now = Date.now()
    for (const [p, at] of [...pending]) {
      if (now - at > PENDING_MS) { pending.delete(p); continue }
      if (list.some(a => a.platform === p && connectedSince(a.connected_at, at))) compteConnecte(p)
    }
  } catch { /* rien */ }
}

// --- Partage, notifications, erreurs d'API ------------------------------------------------------------------------
const seenShares = new Set<string>()
export function partageRecu(cle: string, proprietes?: Props) {
  if (seenShares.has(cle)) return
  seenShares.add(cle)
  track('partage_recu', proprietes)
}

const seenNotifications = new Set<string>()
export function notificationOuverte(cle: string, type: string) {
  if (seenNotifications.has(cle)) return
  seenNotifications.add(cle)
  track('notification_ouverte', { type: type.slice(0, 40) })
}

// Une même erreur (chemin + statut) au plus une fois par minute : hors réseau, l'app ne noie pas la mesure.
const apiThrottle = makeThrottle(60_000)
/** Réponse 5xx ou réseau injoignable du client HTTP (lib/http.ts). */
export function erreurApi(path: string, statut: number) {
  if (!ph || !isApiFailure(statut)) return
  try {
    const chemin = cleanPath(path)
    if (apiThrottle(`${chemin} ${statut}`, Date.now())) track('erreur_api', { chemin, statut })
  } catch { /* rien */ }
}
