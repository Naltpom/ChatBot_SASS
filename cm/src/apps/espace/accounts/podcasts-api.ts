// Appels de l'API pour les podcasts par flux RSS : émission (le compte de la plateforme podcast : création,
// réglages, reconnexion), épisodes (modification, retrait du flux, image, transcription), aperçu du flux, écoutes.
// Un épisode naît d'une publication (Nouvelle publication) ; la déconnexion passe par celle de tous les comptes
// (disconnect de api.ts, chemin du registre commun). Contrat : api/src/routers/cm_podcast.py (docs/CM_ROUTINES.md §13).
import { ApiError, call, scopeQuery, type Account } from '../../../lib/api'
import type { Category, DirectoryId, EpisodeType, PodcastEpisode, PodcastShow, PodcastStats, ShowType } from '../../../core/apps/content/composer/podcast.ts'
import { getLang, t } from '../../../lib/i18n'

export type { PodcastEpisode, PodcastShow, PodcastStats } from '../../../core/apps/content/composer/podcast.ts'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export interface ShowInput {
  org_id?: number | null
  slug?: string
  title?: string
  subtitle?: string | null
  description?: string
  author?: string
  owner_name?: string | null
  owner_email?: string
  language?: string
  categories?: Category[]
  explicit?: boolean
  show_type?: ShowType
  website?: string | null
  copyright?: string | null
  locked?: boolean
  listings?: Partial<Record<DirectoryId, string | null>>
}

export interface EpisodeInput {
  title?: string
  description?: string
  episode_number?: number | null
  season_number?: number | null
  episode_type?: EpisodeType
  explicit?: boolean | null
}

export interface FeedPreview {
  feed_url: string; xml: string; last_build: string | null; missing: string[]; published: number; scheduled: number
}

export const getShow = (id: number) => call<PodcastShow & { episodes: PodcastEpisode[] }>(`/api/cm/podcasts/${id}`)
export const createShow = (body: ShowInput) => send<PodcastShow>('POST', '/api/cm/podcasts', body)
export const updateShow = (id: number, body: ShowInput) => send<PodcastShow>('PATCH', `/api/cm/podcasts/${id}`, body)
export const getFeedPreview = (id: number) => call<FeedPreview>(`/api/cm/podcasts/${id}/feed-preview`)
export const getShowStats = (id: number, days = 30) => call<PodcastStats>(`/api/cm/podcasts/${id}/stats?days=${days}`)
/** Émission déconnectée reprise par son propriétaire : ses publications à venir reprennent. */
export const reconnectShow = (id: number, org: number | null) =>
  send<Account>('POST', `/api/cm/podcast/accounts/${id}/reconnect${scopeQuery(org)}`)

export const updateEpisode = (id: number, body: EpisodeInput) => send<PodcastEpisode>('PATCH', `/api/cm/podcasts/episodes/${id}`, body)
export const deleteEpisode = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/podcasts/episodes/${id}`)
/** Préparation du son relancée : épisode sans publication seulement (celui d'une publication se relance depuis le
 *  planning). */
export const retryAudio = (id: number) => send<PodcastEpisode>('POST', `/api/cm/podcasts/episodes/${id}/retry-audio`)
export const deleteEpisodeImage = (id: number) => send<PodcastEpisode>('DELETE', `/api/cm/podcasts/episodes/${id}/image`)
export const deleteTranscript = (id: number) => send<PodcastEpisode>('DELETE', `/api/cm/podcasts/episodes/${id}/transcript`)
/** Écoute avant publication (session du site). */
export const privateAudioUrl = (id: number) => `/api/cm/podcasts/episodes/${id}/audio`

/** Envoi d'octets bruts (image, transcription), avec trois nouvelles tentatives sur erreur réseau ou
 *  serveur. */
async function putBytes(path: string, body: Blob, type = 'application/octet-stream'): Promise<unknown> {
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await fetch(path, {
        method: 'PUT', body, credentials: 'same-origin',
        headers: { 'Content-Type': type, 'X-Chapote-App': 'cm', 'X-Chapote-Lang': getLang() },
      })
    } catch {
      if (attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.ok) return res.json().catch(() => null)
    if (res.status >= 500 && attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    try {
      const b = await res.json()
      if (typeof b?.detail === 'string') message = b.detail
      else if (typeof b?.detail?.message === 'string') message = b.detail.message
    } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message)
  }
}

export const putShowImage = (id: number, file: Blob) => putBytes(`/api/cm/podcasts/${id}/image`, file, file.type || 'image/jpeg') as Promise<PodcastShow>
export const putEpisodeImage = (id: number, file: Blob) => putBytes(`/api/cm/podcasts/episodes/${id}/image`, file, file.type || 'image/jpeg') as Promise<PodcastEpisode>
export const putTranscript = (id: number, file: Blob, format: string) =>
  putBytes(`/api/cm/podcasts/episodes/${id}/transcript?format=${encodeURIComponent(format)}`, file, 'text/plain') as Promise<PodcastEpisode>
