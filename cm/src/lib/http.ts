import { getLang, t } from './i18n'
import { isAuthFlow } from './security-logic'
import { PLATFORMS_HEADER, PLATFORMS_HEADER_VALUE } from '../core/socle/platforms.ts'
import type { ScopeArg } from '../core/socle/types-accounts.ts'
import { cleanPath, track } from './analytics'

export type ApiErrorData = { code?: string; message?: string; claim_token?: string; detail?: string | { code?: string; message?: string }; [key: string]: unknown }

export class ApiError extends Error {
  /** `data` : détail structuré renvoyé par l'API (ex. { code: 'account_taken', claim_token }). */
  constructor(public status: number, message: string, public data?: ApiErrorData) { super(message) }
}

// Session perdue en cours d'usage (expirée, ou déconnectée depuis un autre appareil) : tout appel répond 401.
// La session (session.tsx) est prévenue une fois et renvoie vers la connexion, qui ramène ensuite à la page.
// Pas pendant les étapes de connexion : un 401 y veut dire « mauvais mot de passe ou code ».
let sessionLost: (() => void) | null = null
export const onSessionLost = (fn: (() => void) | null) => { sessionLost = fn }

/** Identité du site pour l'API : langue affichée (messages des réponses ; les routes qui enregistrent la langue
 *  reçoivent celle du réglage, notifications-api.ts), et plateformes que le site sait afficher. */
export const appHeaders = () => ({ 'X-Chapote-App': 'cm', 'X-Chapote-Lang': getLang(), [PLATFORMS_HEADER]: PLATFORMS_HEADER_VALUE })

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  return (await callRaw<T>(path, init)).body
}

export async function callRaw<T>(path: string, init?: RequestInit): Promise<{ body: T; res: Response }> {
  let res: Response
  try {
    res = await fetch(path, {
      ...init,
      credentials: 'same-origin',
      // Fichiers (FormData) : le navigateur pose lui-même l'en-tête multipart et sa limite.
      headers: { ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...appHeaders(), ...(init?.headers || {}) },
    })
  } catch {
    track('erreur_api', { chemin: cleanPath(path), statut: 0 })
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401 && !isAuthFlow(path)) sessionLost?.()
  if (res.status >= 500) track('erreur_api', { chemin: cleanPath(path), statut: res.status })
  if (!res.ok) {
    // Bêta privée ou maintenance (cm/core/launch.py) : la session relit l'état et affiche la bonne page.
    const access = res.headers.get('X-Cm-Access')
    if (access && typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('cm-access', { detail: access }))
    let message = t('Erreur {status}', { status: res.status })
    let data: ApiErrorData | undefined
    try {
      const body = await res.json()
      const d = body?.detail
      if (typeof d === 'string') message = d
      else if (d && typeof d === 'object' && !Array.isArray(d) && d.message) { message = d.message; data = d }
      else if (Array.isArray(d) && d[0]?.msg) message = t('Champ invalide : {detail}', { detail: d[0].msg })
      else if (body?.message) message = body.message
    } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message, data)
  }
  return { body: (res.status === 204 ? null : await res.json()) as T, res }
}

/** Une page de résultats et le curseur de la suivante (en-tête X-Next-Cursor). */
export interface Page<T> { items: T[]; next: string | null }
export async function callPage<T>(path: string): Promise<Page<T>> {
  const { body, res } = await callRaw<T[]>(path)
  return { items: body, next: res.headers.get('X-Next-Cursor') }
}

export const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

/** Fichier lu en entier pour être enregistré ; `disposition` : en-tête Content-Disposition (nom proposé). */
export async function fetchFile(path: string): Promise<{ blob: Blob; disposition: string | null }> {
  let res: Response
  try {
    res = await fetch(path, { credentials: 'same-origin', headers: appHeaders() })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401) sessionLost?.()
  if (!res.ok) throw new ApiError(res.status, t('Erreur {status}', { status: res.status }))
  return { blob: await res.blob(), disposition: res.headers.get('Content-Disposition') }
}

/** Paramètres du périmètre (espace, groupe, compte ou vue combinée) et autres, en requête d'URL. */
export const scopeQuery = (scope: ScopeArg, extra: Record<string, string | number | undefined> = {}) => {
  const p = new URLSearchParams()
  const org = typeof scope === 'object' && scope !== null ? scope.org : scope
  const group = typeof scope === 'object' && scope !== null ? scope.group : null
  const account = typeof scope === 'object' && scope !== null ? scope.account : null
  const multi = typeof scope === 'object' && scope !== null ? scope.scope : null
  if (multi) p.set('scope', multi)
  else if (org != null) p.set('org_id', String(org))
  if (multi) { /* périmètre combiné : rien d'autre */ }
  else if (account) p.set('account', account)
  else if (group != null) p.set('group_id', String(group))
  for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

/** Morceau d'un envoi en plusieurs parties : relancé 3 fois sur coupure réseau ou erreur serveur. */
export async function putChunk(path: string, bytes: Blob): Promise<Response> {
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await fetch(path, {
        method: 'PUT', body: bytes, credentials: 'same-origin',
        headers: { 'Content-Type': 'application/octet-stream', ...appHeaders() },
      })
    } catch {
      if (attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.ok) return res
    if (res.status >= 500 && attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') message = b.detail } catch { /* */ }
    throw new ApiError(res.status, message)
  }
}
