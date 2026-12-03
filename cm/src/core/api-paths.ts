// FICHIER COPIÉ depuis shared/cm-core/api-paths.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Adresses de l'API cm communes au site (cm/) et à l'app (mobile/) : chaque projet garde son propre client HTTP
// (cookies sur le site, jeton dans l'app), mais les routes et leurs paramètres sont écrits une seule fois ici.
// Source unique : shared/cm-core/ (voir accounts.ts).
import type { Platform } from './types.ts'

type AccRef = { platform: Platform; id: number; org_id?: number | null }
const qs = (p: Record<string, string | number | null | undefined>) => {
  const s = Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&')
  return s ? `?${s}` : ''
}

/** Tous mes comptes et ceux partagés avec moi, déconnectés gardés compris (page Comptes, fiche compte). */
export const accountsAllPath = () => '/api/cm/accounts?scope=all&disconnected=1'
/** Tiroirs de la personne (avec leur Drive) : api-app.ts → getSpaces. */
export const spacesPath = () => '/api/cm/spaces'
/** Stockage Drive d'un espace (null = comptes perso). */
export const storagePath = (org: number | null) => `/api/cm/drive/storages${qs({ org_id: org })}`
/** « Supprimer les données » d'un compte déconnecté : aperçu (GET), suppression (POST), code par e-mail (`/code`). */
export const erasePath = (a: AccRef, tail: '' | '/code' = '', posts?: 'future' | 'all') =>
  `/api/cm/accounts/${a.platform}/${a.id}/erase${tail}${qs({ org_id: a.org_id ?? null, posts })}`

// ---- Médias servis par l'API (lus avec la session : cookie sur le site, en-têtes de l'app)
/** Miniature d'une publication. */
export const postThumbnailPath = (id: number) => `/api/cm/posts/${id}/thumbnail`
/** Vidéo d'une publication (lecture, « Télécharger la vidéo »). */
export const postVideoPath = (id: number) => `/api/cm/posts/${id}/video`
/** Lecture d'une vidéo de la bibliothèque : l'adresse donnée par l'API (`stream`), sinon l'adresse connue. */
export const assetStreamPath = (a: { id: number; stream?: string | null }) => a.stream || `/api/cm/assets/${a.id}/stream`

/** Ajoute le tiroir (`org_id`) à une adresse qui ne l'a pas encore. L'app le donne aux adresses de lecture
 *  (facultatif pour le serveur, qui sait le déduire) ; le site n'en ajoute pas. */
export function withOrg(url: string, org: number | null | undefined): string {
  if (org == null || /[?&]org_id=/.test(url)) return url
  return `${url}${url.includes('?') ? '&' : '?'}org_id=${org}`
}
/** Adresse absolue d'un chemin de l'API (« /api/cm/assets/3/stream ») ; une adresse déjà absolue reste telle quelle. */
export const absoluteUrl = (base: string, path: string) =>
  (/^https?:\/\//.test(path) ? path : base.replace(/\/$/, '') + (path.startsWith('/') ? path : `/${path}`))
/** Adresse complète d'un média de l'API, avec le tiroir si besoin ; null sans chemin. */
export function mediaUrl(base: string, path: string | null | undefined, org: number | null = null): string | null {
  return path ? withOrg(absoluteUrl(base, path), org) : null
}

// ---- Envois de fichiers (corps = les octets ; découpage : upload-plan.ts)
/** Morceau `index` d'une publication ; `item` : élément d'un carrousel. */
export const partPath = (postId: number, index: number, item?: number | null) =>
  (item == null ? `/api/cm/posts/${postId}/parts/${index}` : `/api/cm/posts/${postId}/items/${item}/parts/${index}`)
/** Couverture personnalisée (JPEG ou PNG). */
export const coverPath = (postId: number) => `/api/cm/posts/${postId}/cover`
/** Photo d'un groupe (PUT : envoi ; GET : lecture, même contrôle d'accès que le groupe). */
export const groupAvatarPath = (id: number) => `/api/cm/groups/${id}/avatar`
