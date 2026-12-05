// Envoi d'une vidéo (ou d'une image) en morceaux, comme le site (POST /posts → PUT /posts/{id}/parts/{n} → submit ;
// carrousel : PUT /posts/{id}/items/{index}/parts/{n}),
// lus un par un dans le fichier (jamais toute la vidéo en mémoire). Couverture : PUT /posts/{id}/cover.
import { fetch as expoFetch } from 'expo/fetch'
import { File } from 'expo-file-system'
import { API_URL, ApiError, authHeaders } from './http'
import { partPlan } from './upload-logic'
import { t } from './i18n'

/** PUT d'un morceau `body` sur `path` (relatif à API_URL) ; rend le corps JSON de la réponse (null si vide ou non JSON).
 *  `retries` : nouveaux essais après une erreur réseau ou une 5xx (attente 1,5 s × essai) ; 0 quand l'appelant gère
 *  lui-même l'attente. Un 401 est relancé une fois avec une session renouvelée. Autre refus : ApiError avec le détail
 *  du serveur (un 403 `twofa_session_required` reste reconnaissable par la re-vérification). */
export async function putBytes<T = unknown>(path: string, body: Uint8Array, contentType = 'application/octet-stream',
  o: { retries?: number } = {}): Promise<T | null> {
  const retries = o.retries ?? 4
  let fails = 0
  let renewed = false
  let force = false
  for (;;) {
    let res: Response
    try {
      res = await expoFetch(API_URL + path, {
        method: 'PUT', body: body as unknown as BodyInit, credentials: 'omit',
        headers: { 'Content-Type': contentType, ...(await authHeaders(force)) },
      }) as unknown as Response
    } catch {
      if (fails < retries) { fails++; await new Promise(r => setTimeout(r, 1500 * fails)); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    force = false
    if (res.ok) {
      const text = await res.text().catch(() => '')
      if (!text) return null
      try { return JSON.parse(text) as T } catch { return null }
    }
    if (res.status === 401 && !renewed) { renewed = force = true; continue }
    if (res.status >= 500 && fails < retries) { fails++; await new Promise(r => setTimeout(r, 1500 * fails)); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    let data: Record<string, unknown> | undefined
    try {
      const b = await res.json()
      const d = b?.detail
      if (typeof d === 'string') message = d
      else if (d && typeof d === 'object' && !Array.isArray(d) && typeof d.message === 'string') { message = d.message; data = d }
    } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message, data)
  }
}

async function put(path: string, body: Uint8Array, contentType: string): Promise<void> {
  await putBytes(path, body, contentType)
}

/** Envoie la vidéo (ou l'image) `uri` au post `postId` ; `onProgress(octets envoyés, total)`. `startAt` : reprise. */
export async function uploadParts(postId: number, uri: string, size: number, partSize: number,
  onProgress: (sent: number, total: number) => void, startAt = 0, isCancelled: () => boolean = () => false): Promise<void> {
  return sendFile(`/api/cm/posts/${postId}/parts`, uri, size, partSize, onProgress, startAt, isCancelled)
}

/** Carrousel : envoie l'élément `index` (PUT /posts/{id}/items/{index}/parts/{n}, mêmes morceaux). */
export async function uploadItemParts(postId: number, index: number, uri: string, size: number, partSize: number,
  onProgress: (sent: number, total: number) => void, startAt = 0): Promise<void> {
  return sendFile(`/api/cm/posts/${postId}/items/${index}/parts`, uri, size, partSize, onProgress, startAt)
}

async function sendFile(base: string, uri: string, size: number, partSize: number,
  onProgress: (sent: number, total: number) => void, startAt = 0, isCancelled: () => boolean = () => false): Promise<void> {
  const file = new File(uri)
  const handle = file.open()
  try {
    for (const p of partPlan(size, partSize)) {
      if (p.index < startAt) continue
      if (isCancelled()) throw new ApiError(0, t('Envoi annulé.'))
      handle.offset = p.start
      const bytes = await handle.readBytes(p.length)
      await put(`${base}/${p.index}`, bytes, 'application/octet-stream')
      onProgress(p.start + p.length, size)
    }
  } finally {
    handle.close()
  }
}

export async function uploadCover(postId: number, uri: string, mime: string): Promise<void> {
  const bytes = await new File(uri).bytes()
  if (bytes.length > 8 * 1024 * 1024) throw new ApiError(400, t('Couverture trop lourde (8 Mo au plus).'))
  await put(`/api/cm/posts/${postId}/cover`, bytes, mime || 'image/jpeg')
}

/** Photo d'un groupe (PUT /api/cm/groups/{id}/avatar, corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus) ; le groupe
 *  revient avec sa nouvelle `avatar_url`. */
export async function uploadGroupAvatar<G>(groupId: number, uri: string, mime: string): Promise<G> {
  const bytes = await new File(uri).bytes()
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await expoFetch(`${API_URL}/api/cm/groups/${groupId}/avatar`, {
        method: 'PUT', body: bytes as unknown as BodyInit, credentials: 'omit',
        headers: { 'Content-Type': mime || 'image/jpeg', ...(await authHeaders(attempt > 0)) },
      }) as unknown as Response
    } catch {
      if (attempt < 2) continue
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.status === 401 && attempt < 2) continue
    if (!res.ok) {
      let message = t('Envoi refusé ({status})', { status: res.status })
      try { const b = await res.json(); if (typeof b?.detail === 'string') message = b.detail } catch { /* corps non JSON */ }
      throw new ApiError(res.status, message)
    }
    return await res.json() as G
  }
}
