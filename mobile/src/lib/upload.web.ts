// Envoi en morceaux sur le web (essai v2.cm.chapote.fr) : mêmes routes et même découpage que ./upload.ts et que le
// site (cm/src/api.ts, putPart) : POST /posts → PUT /posts/{id}/parts/{n} (Blob.slice : jamais toute la vidéo en
// mémoire) → submit ; carrousel : /items/{index}/parts/{n} ; couverture : PUT /posts/{id}/cover. Même origine,
// cookie de session joint par le navigateur. Mêmes exports que ./upload.ts.
//
// Le sélecteur (expo-image-picker, version web) rend une adresse blob: faite par URL.createObjectURL(fichier) : on
// garde le File derrière chaque adresse pour le découper sans le recopier (sinon : relu par fetch(blob:)).
import { API_URL, ApiError, authHeaders } from './http'
import { partPlan } from './upload-logic'
import { t } from './i18n'

const blobs = new Map<string, Blob>()
const U = (globalThis as { URL?: typeof URL }).URL
if (U && typeof U.createObjectURL === 'function' && !(U as unknown as { __cmKeep?: boolean }).__cmKeep) {
  const create = U.createObjectURL.bind(U), revoke = U.revokeObjectURL.bind(U)
  U.createObjectURL = (obj: Blob | MediaSource) => { const u = create(obj); if (obj instanceof Blob) blobs.set(u, obj); return u }
  U.revokeObjectURL = (u: string) => { blobs.delete(u); revoke(u) }
  ;(U as unknown as { __cmKeep?: boolean }).__cmKeep = true
}

/** Le fichier choisi derrière une adresse blob: (ou data:, http:) du sélecteur. */
async function blobOf(uri: string): Promise<Blob> {
  const kept = blobs.get(uri)
  if (kept) return kept
  try { return await (await fetch(uri)).blob() } catch { throw new ApiError(0, t('Fichier illisible : choisissez-le de nouveau.')) }
}

async function put(path: string, body: Blob, contentType: string): Promise<Response> {
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await fetch(API_URL + path, {
        method: 'PUT', body, credentials: 'same-origin',
        headers: { ...(await authHeaders()), 'Content-Type': contentType },
      })
    } catch {
      if (attempt < 4) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.ok) return res
    if (res.status >= 500 && attempt < 4) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') message = b.detail } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message)
  }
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
  const file = await blobOf(uri)
  const total = size || file.size
  for (const p of partPlan(total, partSize)) {
    if (p.index < startAt) continue
    if (isCancelled()) throw new ApiError(0, t('Envoi annulé.'))
    await put(`${base}/${p.index}`, file.slice(p.start, p.start + p.length), 'application/octet-stream')
    onProgress(p.start + p.length, total)
  }
}

export async function uploadCover(postId: number, uri: string, mime: string): Promise<void> {
  const image = await blobOf(uri)
  if (image.size > 8 * 1024 * 1024) throw new ApiError(400, t('Couverture trop lourde (8 Mo au plus).'))
  await put(`/api/cm/posts/${postId}/cover`, image, mime || image.type || 'image/jpeg')
}

/** Photo d'un groupe (PUT /api/cm/groups/{id}/avatar, corps = l'image) ; le groupe revient avec sa `avatar_url`. */
export async function uploadGroupAvatar<G>(groupId: number, uri: string, mime: string): Promise<G> {
  const image = await blobOf(uri)
  const res = await put(`/api/cm/groups/${groupId}/avatar`, image, mime || image.type || 'image/jpeg')
  return await res.json() as G
}
