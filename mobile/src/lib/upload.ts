// Envoi d'une vidéo (ou d'une image) en morceaux, comme le site (POST /posts → PUT /posts/{id}/parts/{n} → submit ;
// carrousel : PUT /posts/{id}/items/{index}/parts/{n}),
// lus un par un dans le fichier (jamais toute la vidéo en mémoire). Couverture : PUT /posts/{id}/cover.
// Découpage, chemins et taille de la couverture : communs avec le site (core/upload-plan.ts, core/api-paths.ts) ;
// l'envoi (expo-file-system, expo/fetch) et ses reprises (4, 401 compris) restent ceux de l'app.
import { fetch as expoFetch } from 'expo/fetch'
import { File } from 'expo-file-system'
import { API_URL, ApiError, authHeaders } from './http'
import { COVER_MAX_BYTES, partPlan } from '../core/upload-plan.ts'
import { coverPath, groupAvatarPath, partPath } from '../core/api-paths.ts'
import { t } from './i18n'

async function put(path: string, body: Uint8Array, contentType: string): Promise<void> {
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await expoFetch(API_URL + path, {
        method: 'PUT', body: body as unknown as BodyInit, credentials: 'omit',
        headers: { 'Content-Type': contentType, ...(await authHeaders(attempt > 0)) },
      }) as unknown as Response
    } catch {
      if (attempt < 4) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.ok) return
    if ((res.status >= 500 || res.status === 401) && attempt < 4) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') message = b.detail } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message)
  }
}

/** Envoie la vidéo (ou l'image) `uri` au post `postId` ; `onProgress(octets envoyés, total)`. `startAt` : reprise. */
export async function uploadParts(postId: number, uri: string, size: number, partSize: number,
  onProgress: (sent: number, total: number) => void, startAt = 0, isCancelled: () => boolean = () => false): Promise<void> {
  return sendFile(postId, null, uri, size, partSize, onProgress, startAt, isCancelled)
}

/** Carrousel : envoie l'élément `index` (PUT /posts/{id}/items/{index}/parts/{n}, mêmes morceaux). */
export async function uploadItemParts(postId: number, index: number, uri: string, size: number, partSize: number,
  onProgress: (sent: number, total: number) => void, startAt = 0): Promise<void> {
  return sendFile(postId, index, uri, size, partSize, onProgress, startAt)
}

/** `item` : élément d'un carrousel (null : la vidéo ou l'image de la publication). */
async function sendFile(postId: number, item: number | null, uri: string, size: number, partSize: number,
  onProgress: (sent: number, total: number) => void, startAt = 0, isCancelled: () => boolean = () => false): Promise<void> {
  const file = new File(uri)
  const handle = file.open()
  try {
    for (const p of partPlan(size, partSize)) {
      if (p.index < startAt) continue
      if (isCancelled()) throw new ApiError(0, t('Envoi annulé.'))
      handle.offset = p.start
      const bytes = await handle.readBytes(p.length)
      await put(partPath(postId, p.index, item), bytes, 'application/octet-stream')
      onProgress(p.start + p.length, size)
    }
  } finally {
    handle.close()
  }
}

export async function uploadCover(postId: number, uri: string, mime: string): Promise<void> {
  const bytes = await new File(uri).bytes()
  if (bytes.length > COVER_MAX_BYTES) throw new ApiError(400, t('Couverture trop lourde (8 Mo au plus).'))
  await put(coverPath(postId), bytes, mime || 'image/jpeg')
}

/** Photo d'un groupe (PUT /api/cm/groups/{id}/avatar, corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus) ; le groupe
 *  revient avec sa nouvelle `avatar_url`. */
export async function uploadGroupAvatar<G>(groupId: number, uri: string, mime: string): Promise<G> {
  const bytes = await new File(uri).bytes()
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await expoFetch(API_URL + groupAvatarPath(groupId), {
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
