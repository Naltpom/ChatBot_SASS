// Assistant Chapote CM : le chatbot de chapote.fr (widget.js), embarqué sur cm.chapote.fr.
//
// DÉSACTIVÉ par défaut et branché sur AUCUNE page : rien ne change tant que le drapeau
// VITE_CM_ASSISTANT=on et la clé publique VITE_CM_ASSISTANT_KEY ne sont pas fournis au build
// (voir docs/WIDGET_CM.md), ET que le composant n'est pas placé dans une page.
//
// Performance : aucun octet du widget au premier affichage. Une bulle légère (même place,
// même taille que celle du widget) est dessinée par React ; widget.js n'est chargé qu'une fois
// la page affichée et le navigateur au repos, ou tout de suite au clic sur la bulle.
//
// Couleur : suit la couleur choisie dans cm (orange, bleu océan, vert forêt : variables CSS
// --primary / --on-primary posées par <html data-palette>) et le mode clair ou sombre de
// l'appareil, y compris quand ils changent pendant la visite.
//
// Données : le widget n'envoie que le chemin de la page (data-url-mode="path" : jamais les
// paramètres ni le fragment) et le parcours sur le site (chemins seulement). La page lui donne
// aussi un simple drapeau visiteur ou membre (data-audience, état actuel seulement, sans
// historique), qui choisit le menu de départ. Aucune donnée de compte (nom, e-mail, téléphone,
// jetons) n'est transmise.
import { getLang, t } from '../lib/i18n'
import { useEffect, useState, useSyncExternalStore } from 'react'
import type { Palette } from '../lib/palette'
import { audienceOf, widgetDataset, type Audience, type Look } from './assistant-logic.ts'

const ENABLED = import.meta.env.VITE_CM_ASSISTANT === 'on'
const BOT_KEY: string = import.meta.env.VITE_CM_ASSISTANT_KEY || ''
const WIDGET_SRC: string = import.meta.env.VITE_CM_ASSISTANT_SRC || 'https://chapote.fr/widget.js'

// Valeurs de secours si les variables CSS ne sont pas lisibles (mêmes valeurs que styles.css) :
// [couleur, texte posé dessus]. Typé par Palette : une couleur ajoutée doit être complétée ici.
const FALLBACK: Record<Palette, { light: [string, string]; dark: [string, string] }> = {
  warm: { light: ['#C93F17', '#ffffff'], dark: ['#FF6A3D', '#1a0e08'] },
  ocean: { light: ['#0066cc', '#ffffff'], dark: ['#2997ff', '#00101f'] },
  forest: { light: ['#1f6b4a', '#ffffff'], dark: ['#5cc495', '#062014'] },
}

const HEX = /^#[0-9a-fA-F]{6}$/

function readLook(): Look {
  // Thème choisi dans cm (<html data-theme="light|dark">), sinon celui de l'appareil.
  const forced = document.documentElement.dataset.theme
  const dark = forced === 'dark' || (forced !== 'light' && (window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false))
  const palette = (document.documentElement.dataset.palette || 'warm') as Palette
  const fb = (FALLBACK[palette] || FALLBACK.warm)[dark ? 'dark' : 'light']
  const css = getComputedStyle(document.documentElement)
  const color = css.getPropertyValue('--primary').trim()
  const colorText = css.getPropertyValue('--on-primary').trim()
  return {
    color: HEX.test(color) ? color : fb[0],
    colorText: HEX.test(colorText) ? colorText : fb[1],
    theme: dark ? 'dark' : 'light',
  }
}

const sameLook = (a: Look | null, b: Look) =>
  !!a && a.color === b.color && a.colorText === b.colorText && a.theme === b.theme

type WidgetApi = {
  open: () => void; close: () => void; setAppearance: (l: Look) => void
  setUserTokenProvider?: (fn: (() => Promise<string | null>) | null) => void
  setAliases?: (map: Record<string, string> | null) => void
  setAudience?: (audience: Audience) => void
}
declare global {
  interface Window { ChapoteWidget?: Record<string, WidgetApi> }
}

const widgetApi = () => window.ChapoteWidget?.[BOT_KEY]

// Audience courante, tenue par le composant : openAssistant() charge le widget sans connaître ses props.
let currentAudience: Audience = 'guest'

/** L'assistant est disponible (activé et clé valide) : la bulle s'affiche alors en bas à droite. */
export const assistantEnabled = ENABLED && /^pk_[A-Za-z0-9_-]{10,64}$/.test(BOT_KEY)
const isReady = () => !!widgetApi()
const subscribeReady = (onChange: () => void) => {
  if (!assistantEnabled) return () => {}
  window.addEventListener('chapote-widget-ready', onChange)
  return () => window.removeEventListener('chapote-widget-ready', onChange)
}
/** Ouvre le panneau de l'assistant (charge le widget au premier appel) : pour un lien « Poser une question ». */
export function openAssistant() { if (assistantEnabled) injectWidget(true) }

/** Charge widget.js une seule fois. `openNow` : ouvrir le panneau (tout de suite s'il est prêt,
 *  sinon dès qu'il l'est). Échec de chargement (réseau, CSP) : la bulle d'attente disparaît. */
function injectWidget(openNow: boolean) {
  if (document.querySelector(`script[data-bot-key="${BOT_KEY}"]`)) {
    if (!openNow) return
    const api = widgetApi()
    if (api) api.open()
    else window.addEventListener('chapote-widget-ready', () => widgetApi()?.open(), { once: true })
    return
  }
  const s = document.createElement('script')
  s.src = WIDGET_SRC
  s.async = true
  s.dataset.botKey = BOT_KEY
  Object.assign(s.dataset, widgetDataset(readLook(), currentAudience, openNow))
  s.addEventListener('error', () => window.dispatchEvent(new CustomEvent('chapote-widget-error', { detail: { key: BOT_KEY } })))
  document.body.append(s)
}

// Info-bulle montrée d'elle-même une seule fois par navigateur (ensuite : au survol et au focus).
const TIP_SEEN = 'cm.assistant-tip-seen'

/** Bulle de l'assistant (secondaire), en bas à droite, avec son info-bulle. `loadOn="click"` : rien n'est chargé
 *  avant le clic. Quand widget.js est prêt, sa bulle prend la place de la nôtre ; l'info-bulle reste (styles.css). */
export default function ChapoteAssistant({ loadOn = 'idle', signedIn = false }: { loadOn?: 'idle' | 'click'; signedIn?: boolean }) {
  const active = assistantEnabled
  const [look, setLook] = useState<Look | null>(null)
  const ready = useSyncExternalStore(subscribeReady, isReady)   // widget.js prêt : sa propre bulle remplace la nôtre
  const [broken, setBroken] = useState(false) // widget indisponible : plus de bulle du tout
  const [loading, setLoading] = useState(false)
  const [intro, setIntro] = useState(false)   // info-bulle affichée d'elle-même (première visite)

  // Première visite : l'info-bulle apparaît 6 s, peu après la bulle, puis plus jamais d'elle-même.
  useEffect(() => {
    if (!active) return
    let seen = true
    try { seen = localStorage.getItem(TIP_SEEN) === '1' } catch { /* stockage indisponible : on ne montre rien */ }
    if (seen) return
    const show = window.setTimeout(() => {
      setIntro(true)
      try { localStorage.setItem(TIP_SEEN, '1') } catch { /* idem */ }
    }, 1500)
    const hide = window.setTimeout(() => setIntro(false), 7500)
    return () => { window.clearTimeout(show); window.clearTimeout(hide) }
  }, [active])

  // Couleur et thème : lecture au montage et quand le widget devient prêt, puis à chaque
  // changement de couleur (data-palette), de thème choisi (data-theme) ou de mode de l'appareil.
  useEffect(() => {
    if (!active) return
    const update = () => {
      const l = readLook()
      setLook(prev => (sameLook(prev, l) ? prev : l))
      widgetApi()?.setAppearance(l)   // sans effet si rien n'a changé (comparaison côté widget)
    }
    update()
    const mo = new MutationObserver(update)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-palette', 'data-theme'] })
    const mq = window.matchMedia?.('(prefers-color-scheme: dark)')
    mq?.addEventListener?.('change', update)
    return () => { mo.disconnect(); mq?.removeEventListener?.('change', update) }
  }, [active, ready])

  // Le widget signale qu'il est en échec.
  useEffect(() => {
    if (!active) return
    const mine = (e: Event) => (e as CustomEvent).detail?.key === BOT_KEY
    const onError = (e: Event) => { if (mine(e)) setBroken(true) }
    window.addEventListener('chapote-widget-error', onError)
    return () => {
      window.removeEventListener('chapote-widget-error', onError)
    }
  }, [active])

  // Mode « mes données » (docs/CM_MCP.md) : connecté, la page fournit au widget un jeton court, demandé à cm
  // juste avant chaque message (204 sans accord IA actif : le bot reste en mode public), et la table
  // alias -> vrai nom pour l'affichage. Rien n'est gardé ailleurs qu'en mémoire.
  useEffect(() => {
    if (!active || !ready) return
    const api = widgetApi()
    if (!api?.setUserTokenProvider) return
    if (!signedIn) { api.setUserTokenProvider(null); api.setAliases?.(null); return }
    api.setUserTokenProvider(async () => {
      try {
        const r = await fetch('/api/cm/assistant/token', { credentials: 'same-origin', headers: { 'X-Chapote-App': 'cm', 'X-Chapote-Lang': getLang() } })
        if (r.status !== 200) { api.setAliases?.(null); return null }
        const j = await r.json() as { token: string; aliases: Record<string, string> }
        api.setAliases?.(j.aliases || null)
        return j.token
      } catch { return null }
    })
    return () => { api.setUserTokenProvider?.(null) }
  }, [active, ready, signedIn])

  // Visiteur ou membre : posé avant tout chargement du widget, puis transmis à chaque connexion ou
  // déconnexion (le widget ouvre alors une nouvelle conversation). Widget sans setAudience : rien.
  useEffect(() => {
    if (!active) return
    currentAudience = audienceOf(signedIn)
    if (ready) widgetApi()?.setAudience?.(currentAudience)
  }, [active, ready, signedIn])

  // Chargement différé : après le premier affichage complet, quand le navigateur est au repos.
  useEffect(() => {
    if (!active || loadOn !== 'idle') return
    let idle: number | undefined
    let timer: number | undefined
    const go = () => injectWidget(false)
    const schedule = () => {
      if (typeof window.requestIdleCallback === 'function') idle = window.requestIdleCallback(go, { timeout: 5000 })
      else timer = setTimeout(go, 2500) as unknown as number
    }
    if (document.readyState === 'complete') schedule()
    else window.addEventListener('load', schedule, { once: true })
    return () => {
      window.removeEventListener('load', schedule)
      if (idle !== undefined) window.cancelIdleCallback?.(idle)
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [active, loadOn])

  if (!active || broken || !look) return null

  const onClick = () => { setLoading(true); setIntro(false); injectWidget(true) }
  // Même texte que le nom de la bulle : masqué aux lecteurs d'écran (ils lisent déjà le nom).
  const tip = <span className={intro && !loading ? 'cm-assistant-tip show' : 'cm-assistant-tip'} aria-hidden="true">{t('Une question ? Demandez à l’assistant')}</span>
  if (ready) return tip

  return (
    <>
      {tip}
      <button
        type="button"
        className="cm-assistant-bubble"
        onClick={onClick}
        aria-label={t('Poser une question à l’assistant')}
        aria-busy={loading || undefined}
        style={{ background: look.color, color: look.colorText }}
      >
        {/* Même icône « ? » que la bulle du widget (icon: help). */}
        <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9.2" /><path d="M9.6 9.4a2.5 2.5 0 1 1 3.4 2.9c-.8.35-1 .9-1 1.7" />
          <circle cx="12" cy="16.8" r="1.15" fill="currentColor" stroke="none" />
        </svg>
      </button>
    </>
  )
}
