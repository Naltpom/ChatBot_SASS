// Cloudflare Turnstile de l'inscription : script chargé seulement quand la config publique donne une clé, widget
// « interaction-only » (invisible tant que Cloudflare ne demande pas de geste).
import { useCallback, useEffect, useRef, useState } from 'react'
import { getLang } from '../../../lib/i18n'

const TURNSTILE_JS = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

export interface TurnstileApi {
  render: (el: HTMLElement, o: Record<string, unknown>) => string
  reset: (id?: string) => void
  remove: (id: string) => void
}

// Lecture sans augmenter `Window` : la page « Donner mon avis » déclare déjà sa propre propriété `turnstile`.
const current = () => (window as { turnstile?: TurnstileApi }).turnstile

let loading: Promise<TurnstileApi> | null = null

/** Charge le script une seule fois ; un échec permet un nouvel essai au montage suivant. */
export function loadTurnstile(): Promise<TurnstileApi> {
  const ready = current()
  if (ready) return Promise.resolve(ready)
  loading ??= new Promise<TurnstileApi>((resolve, reject) => {
    let s = document.querySelector<HTMLScriptElement>(`script[src="${TURNSTILE_JS}"]`)
    if (!s) { s = document.createElement('script'); s.src = TURNSTILE_JS; s.async = true; s.defer = true; document.head.append(s) }
    s.addEventListener('load', () => { const api = current(); if (api) resolve(api); else reject(new Error('turnstile')) })
    s.addEventListener('error', () => reject(new Error('turnstile')))
  }).catch((e: unknown) => { loading = null; throw e })
  return loading
}

/** Widget dans l'élément passé à `box` (ref de rappel) dès qu'une clé est donnée. `token` : jeton du défi réussi (null
 *  tant qu'il n'est pas là ou après expiration) ; `failed` : script ou défi en erreur ; `reset` : nouveau défi, le jeton
 *  précédent ayant servi. */
export function useTurnstile(siteKey: string | null | undefined, action: string) {
  const [box, setBox] = useState<HTMLDivElement | null>(null)
  const widget = useRef<string | null>(null)
  const [token, setToken] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!siteKey || !box) return
    let cancelled = false
    loadTurnstile().then(api => {
      if (cancelled || widget.current) return
      widget.current = api.render(box, {
        sitekey: siteKey, action, language: getLang(), theme: 'auto', appearance: 'interaction-only',
        callback: (v: string) => { setToken(v); setFailed(false) },
        'expired-callback': () => setToken(null),
        'error-callback': () => { setToken(null); setFailed(true) },
      })
    }).catch(() => { if (!cancelled) setFailed(true) })
    return () => { cancelled = true; if (widget.current) { current()?.remove(widget.current); widget.current = null } }
  }, [siteKey, action, box])

  const reset = useCallback(() => {
    setToken(null)
    if (widget.current) current()?.reset(widget.current)
  }, [])

  return { box: setBox, token, failed, reset }
}
