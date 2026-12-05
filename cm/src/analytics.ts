// Mesure d'audience de cm.chapote.fr (docs/ANALYTICS.md) : PostHog (serveur UE) et, avec accord, Microsoft Clarity.
// - Sans accord (choix pas encore fait ou refusé) : PostHog anonyme, en mémoire seulement (rien n'est écrit sur
//   l'appareil, un nouvel anonyme à chaque chargement de page), pas de film des visites, pas de Clarity.
// - Refus : rien de plus que ci-dessus (mesure d'audience anonyme, exemptée de consentement par la CNIL).
// - Accord : PostHog garde son identifiant (cookie), relie les visites au compte (id seulement, jamais l'e-mail),
//   filme les visites (champs de saisie masqués) ; Clarity est chargé.
// PostHog passe par /ingest (relais nginx, même origine : rien à ouvrir dans la CSP, pas bloqué par les bloqueurs).
// Rien n'est envoyé sans clé (VITE_POSTHOG_KEY) ; le staff (superadmin) n'est pas compté, sauf `localStorage
// cm.analytics.staff = 1` pour essayer. PostHog est chargé après l'affichage (il ne ralentit pas la page) ; les
// événements d'avant sont gardés et envoyés ensuite.
import type { PostHog } from 'posthog-js'

const KEY = (import.meta.env?.VITE_POSTHOG_KEY as string | undefined) || ''
const CLARITY_ID = (import.meta.env?.VITE_CLARITY_ID as string | undefined) || ''
const CONSENT_KEY = 'cm.consent.mesure'

export type Consent = 'oui' | 'non' | null

export function getConsent(): Consent {
  try { const v = localStorage.getItem(CONSENT_KEY); return v === 'oui' || v === 'non' ? v : null } catch { return null }
}

const listeners = new Set<(c: Consent) => void>()
export function onConsent(fn: (c: Consent) => void): () => void { listeners.add(fn); return () => { listeners.delete(fn) } }

/* Le bon moment pour demander l'accord (Nathan, 04/12/2026) : pas à l'arrivée, mais juste après un moment positif
   (ticket de la bêta, réseau connecté, vidéo programmée ou brouillon, inscription terminée). La demande tient pour
   la visite (sessionStorage) : elle survit au changement de page qui suit souvent ces moments. */
const MOMENTS = new Set(['liste_attente_ticket', 'compte_connecte', 'video_programmee', 'brouillon_cree', 'inscription_terminee'])
const ASK_KEY = 'cm.consent.demande'
const askListeners = new Set<() => void>()
export function consentAsked(): boolean {
  try { return sessionStorage.getItem(ASK_KEY) === '1' } catch { return false }
}
export function onConsentAsk(fn: () => void): () => void { askListeners.add(fn); return () => { askListeners.delete(fn) } }
/** Demande l'accord maintenant (sans effet si le choix est déjà fait). */
export function askConsent() {
  if (getConsent() !== null) return
  try { sessionStorage.setItem(ASK_KEY, '1') } catch { /* stockage indisponible : pour cette page seulement */ }
  askListeners.forEach(fn => fn())
}

/** Zone à ne jamais capter (jeton, secret, adresse qui contient un jeton), à étaler sur son élément racine en combinant
 *  `className` avec ses propres classes. `ph-no-capture` : PostHog n'envoie aucun clic, rageclick, dead click ni texte
 *  d'un élément qui l'a sur lui ou un parent, et le film le remplace par un bloc vide ; `data-ph-mask` : texte masqué
 *  par le film (maskTextSelector ci-dessous) ; `data-clarity-mask` : Clarity masque la zone. */
export const SENSITIVE_ATTRS = { className: 'ph-no-capture', 'data-ph-mask': '', 'data-clarity-mask': 'True' } as const

/** Les chemins à identifiant regroupés : /brouillon/123/lancer → /brouillon/:id/lancer. */
export function cleanPath(path: string): string {
  return path.split('?')[0].split('#')[0]
    .replaceAll(/\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?=\/|$)/gi, '/:id')
    .replaceAll(/\/\d+(?=\/|$)/g, '/:id')
}

let ph: PostHog | null = null
let loading: Promise<PostHog | null> | null = null
let staff = false
let userId: number | null = null
const queue: [string, Record<string, unknown> | undefined][] = []

const enabled = () => !!KEY && typeof window !== 'undefined' && !staff

function load(): Promise<PostHog | null> {
  if (loading) return loading
  loading = import('posthog-js').then(({ default: posthog }) => {
    const yes = getConsent() === 'oui'
    posthog.init(KEY, {
      api_host: '/ingest',
      ui_host: 'https://eu.posthog.com',
      persistence: yes ? 'localStorage+cookie' : 'memory',
      person_profiles: 'identified_only',
      capture_pageview: 'history_change',
      capture_pageleave: true,
      autocapture: true,
      rageclick: true,
      capture_dead_clicks: true,
      capture_exceptions: true,
      // Vitesse réelle de chaque page chez les visiteurs (LCP, INP, CLS, FCP) : complète CrUX, même à faible trafic.
      capture_performance: { web_vitals: true, network_timing: false },
      disable_session_recording: !yes,
      disable_surveys: true,
      // Essais de bout en bout (navigateur sans écran, vu comme un robot) : `localStorage cm.analytics.e2e = 1`.
      opt_out_useragent_filter: (() => { try { return localStorage.getItem('cm.analytics.e2e') === '1' } catch { return false } })(),
      session_recording: { maskAllInputs: true, maskTextSelector: '[data-ph-mask]' },
      // Pas de texte saisi ni d'adresse dans les propriétés automatiques.
      mask_all_text: false,
      mask_all_element_attributes: false,
    })
    posthog.register({ plateforme: 'web', site: 'cm' })
    ph = posthog
    if (yes && userId != null) posthog.identify(String(userId))
    for (const [e, p] of queue.splice(0)) posthog.capture(e, p)
    return posthog
  }).catch(() => null)
  return loading
}

/** Au démarrage du site : PostHog après l'affichage, Clarity si l'accord est déjà donné. */
export function initAnalytics() {
  if (typeof window === 'undefined') return
  if (getConsent() === 'oui') loadClarity()
  if (!KEY) return
  const go = () => { if (enabled()) void load() }
  const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }
  if (w.requestIdleCallback) w.requestIdleCallback(go, { timeout: 3000 }); else window.setTimeout(go, 1200)
}

/** Un événement (noms communs au site et à l'app : docs/ANALYTICS.md). Jamais de texte saisi, d'e-mail ni de nom. */
export function track(event: string, props?: Record<string, unknown>) {
  if (MOMENTS.has(event) && consentNeeded()) askConsent()
  if (!enabled()) return
  try {
    if (ph) ph.capture(event, props)
    else { if (queue.length < 100) queue.push([event, props]); void load() }
  } catch { /* la mesure ne doit jamais gêner le site */ }
}

/** Personne connectée : rattachée à son compte (id seulement) si elle a accepté ; staff : pas mesuré. */
export function setUser(me: { id: number; is_superadmin?: boolean } | null) {
  let force = false
  try { force = localStorage.getItem('cm.analytics.staff') === '1' } catch { /* stockage indisponible */ }
  const wasStaff = staff
  staff = !!me?.is_superadmin && !force
  if (staff && ph) { try { ph.opt_out_capturing() } catch { /* rien */ } return }
  if (wasStaff && !staff && ph) { try { ph.opt_in_capturing() } catch { /* rien */ } }
  const id = me?.id ?? null
  if (id === userId) return
  const before = userId
  userId = id
  if (!ph) return
  try {
    if (id != null && getConsent() === 'oui') ph.identify(String(id))
    else if (id == null && before != null) ph.reset()
  } catch { /* rien */ }
}

/** Choix du bandeau (ou de la page Confidentialité). Un retrait d'accord recharge la page : plus rien ne reste. */
export function setConsent(c: 'oui' | 'non') {
  const before = getConsent()
  try { localStorage.setItem(CONSENT_KEY, c); sessionStorage.removeItem(ASK_KEY) } catch { /* stockage indisponible : choix gardé pour cette visite */ }
  listeners.forEach(fn => fn(c))
  if (c === 'oui') {
    loadClarity()
    if (ph) {
      try {
        ph.set_config({ persistence: 'localStorage+cookie', disable_session_recording: false })
        ph.startSessionRecording()
        if (userId != null) ph.identify(String(userId))
      } catch { /* rien */ }
    }
    track('consentement', { choix: 'oui' })
  } else {
    track('consentement', { choix: 'non' })
    if (before === 'oui') {
      try {
        ph?.reset()
        for (const k of Object.keys(localStorage)) if (k.startsWith('ph_') || k.startsWith('_clck') || k.startsWith('_clsk')) localStorage.removeItem(k)
        for (const ck of document.cookie.split(';')) {
          const name = ck.split('=')[0].trim()
          if (/^(ph_|_clck|_clsk|CLID|MUID|ANONCHK|SM)/.test(name)) {
            document.cookie = `${name}=; Max-Age=0; path=/`
            document.cookie = `${name}=; Max-Age=0; path=/; domain=.${location.hostname.split('.').slice(-2).join('.')}`
          }
        }
      } catch { /* rien */ }
      window.setTimeout(() => location.reload(), 150)
    }
  }
}

let clarityOn = false
function loadClarity() {
  if (clarityOn || !CLARITY_ID || staff) return
  clarityOn = true
  type Clarity = ((...a: unknown[]) => void) & { q?: unknown[][] }
  const w = window as Window & { clarity?: Clarity }
  w.clarity = w.clarity || (((...a: unknown[]) => { const c = w.clarity; if (c) (c.q = c.q || []).push(a) }) as Clarity)
  // Accord donné (Clarity attend ce signal pour les visiteurs de l'UE) ; pas de publicité.
  w.clarity('consentv2', { ad_Storage: 'denied', analytics_Storage: 'granted' })
  const s = document.createElement('script')
  s.async = true
  s.src = `https://www.clarity.ms/tag/${encodeURIComponent(CLARITY_ID)}`
  document.head.append(s)
}

/** Le bandeau n'a de sens que si un outil à cookies est branché. */
export const consentNeeded = () => !!KEY || !!CLARITY_ID
