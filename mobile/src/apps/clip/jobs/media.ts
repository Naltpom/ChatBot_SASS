// Médias de Clip Maker (vignettes, posters, clips, aperçu du studio) : authentifiés par le cookie de session, jamais par
// un jeton dans l'adresse. Les en-têtes donnés à expo-image et expo-video sont figés à la création de la source : un
// nouvel objet d'en-têtes à chaque changement de session (renouvelée ou re-vérifiée) recrée les sources.
import { useEffect, useState } from 'react'
import { API_URL, authHeaders, onSessionChange, sessionCookie, sessionExpiresAt } from '../../../lib/http'
import { changeListeners } from '../../../lib/session-events'
import { CLIP_BASE } from '../../../core/apps/clip/jobs/clip.ts'
import { getStatus } from '../api'

const reloads = changeListeners()

/** Recharge tous les médias affichés (nouvelles sources, mêmes adresses). */
export function refreshMedia(): void {
  reloads.emit()
}

/** En-têtes des médias ; null tant que la session n'est pas prête. */
export function useMediaHeaders(): Record<string, string> | null {
  const [headers, setHeaders] = useState<Record<string, string> | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const bump = () => setTick(n => n + 1)
    const offSession = onSessionChange(bump)
    const offReload = reloads.on(bump)
    return () => { offSession(); offReload() }
  }, [])
  useEffect(() => {
    let alive = true
    authHeaders().then(h => { if (alive) setHeaders({ ...h }) }).catch(() => {})
    return () => { alive = false }
  }, [tick])
  return headers
}

export function mediaSource(path: string, headers: Record<string, string>): { uri: string; headers: Record<string, string> } {
  return { uri: API_URL + path, headers }
}

const RECHECK_MS = 15000
let recheck: Promise<void> | null = null
let lastRecheck = 0

/** Média refusé (session expirée) : un appel à l'API renouvelle la session, puis les médias sont rechargés. Un seul
 *  appel à la fois et au plus un toutes les 15 s, pour qu'une liste de vignettes en erreur ne le répète pas. */
export function onMediaError(e?: unknown): Promise<void> {
  const text = typeof e === 'string' ? e : (e as { message?: string; error?: string } | null)?.message ?? (e as { error?: string } | null)?.error ?? ''
  const status = /\b(4\d\d|5\d\d)\b/.exec(String(text))?.[1]
  if (status && status !== '401' && status !== '403') return Promise.resolve()
  if (recheck) return recheck
  if (Date.now() - lastRecheck < RECHECK_MS) return Promise.resolve()
  lastRecheck = Date.now()
  const before = sessionExpiresAt()
  recheck = getStatus()
    .then(() => { if (sessionExpiresAt() !== before) refreshMedia() })
    .catch(() => {})
    .finally(() => { recheck = null })
  return recheck
}

const SESSION_MAX_AGE_S = 3600
const cookiePath = (jobId: string) => `${CLIP_BASE}/jobs/${encodeURIComponent(jobId)}/`

/** Cookie de session à poser par `document.cookie` dans la page de l'aperçu : limité aux fichiers du projet, jamais
 *  plus long que la session en cours. */
export async function webSessionCookie(jobId: string): Promise<string> {
  const token = await sessionCookie()
  const until = sessionExpiresAt()
  const left = until == null ? 0 : Math.floor((until - Date.now()) / 1000)
  const maxAge = Math.min(SESSION_MAX_AGE_S, Math.max(0, left))
  return `chapote_session=${token}; Path=${cookiePath(jobId)}; Secure; SameSite=Strict; Max-Age=${maxAge}`
}

/** Même cookie, effacé (à la sortie du studio). */
export function clearWebSessionCookie(jobId: string): string {
  return `chapote_session=; Path=${cookiePath(jobId)}; Secure; SameSite=Strict; Max-Age=0`
}
