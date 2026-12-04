// Appels de l'API pour les podcasts par flux RSS (user story 57) : émissions, épisodes, envoi du son par morceaux,
// image, transcription, aperçu du flux, écoutes. Contrat : api/src/routers/cm_podcast.py (docs/CM_ROUTINES.md §13).
import { ApiError, call, scopeQuery } from '../api'
import type { Category, DirectoryId, EpisodeType, PodcastEpisode, PodcastShow, PodcastStats, ShowType } from '../core/podcast.ts'
import { getLang, t } from '../i18n'

export type { PodcastEpisode, PodcastShow, PodcastStats } from '../core/podcast.ts'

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
  description_html?: string | null
  publish_at?: string | null
  publish_now?: boolean
  episode_number?: number | null
  season_number?: number | null
  episode_type?: EpisodeType
  explicit?: boolean | null
  ref?: string | null
  source?: { kind: 'upload'; file_name: string; size: number } | { kind: 'asset' | 'post'; id: number }
}

export interface FeedPreview {
  feed_url: string; xml: string; last_build: string | null; missing: string[]; published: number; scheduled: number
}

export const getShows = (org: number | null) => call<PodcastShow[]>(`/api/cm/podcasts${scopeQuery(org)}`)
export const getShow = (id: number) => call<PodcastShow & { episodes: PodcastEpisode[] }>(`/api/cm/podcasts/${id}`)
export const createShow = (body: ShowInput) => send<PodcastShow>('POST', '/api/cm/podcasts', body)
export const updateShow = (id: number, body: ShowInput) => send<PodcastShow>('PATCH', `/api/cm/podcasts/${id}`, body)
export const deleteShow = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/podcasts/${id}`)
export const getFeedPreview = (id: number) => call<FeedPreview>(`/api/cm/podcasts/${id}/feed-preview`)
export const getShowStats = (id: number, days = 30) => call<PodcastStats>(`/api/cm/podcasts/${id}/stats?days=${days}`)
export const getAllStats = (org: number | null, days = 30) =>
  call<{ days: number; shows: (PodcastStats & { show: { id: number; title: string; slug: string; image_url: string | null } })[] }>(
    `/api/cm/podcasts/stats${scopeQuery(org, { days })}`)

export const createEpisode = (showId: number, body: EpisodeInput) => send<PodcastEpisode>('POST', `/api/cm/podcasts/${showId}/episodes`, body)
export const getEpisode = (id: number) => call<PodcastEpisode>(`/api/cm/podcasts/episodes/${id}`)
export const updateEpisode = (id: number, body: EpisodeInput) => send<PodcastEpisode>('PATCH', `/api/cm/podcasts/episodes/${id}`, body)
export const deleteEpisode = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/podcasts/episodes/${id}`)
export const completeEpisode = (id: number) => send<PodcastEpisode>('POST', `/api/cm/podcasts/episodes/${id}/complete`)
export const retryAudio = (id: number) => send<PodcastEpisode>('POST', `/api/cm/podcasts/episodes/${id}/retry-audio`)
export const deleteEpisodeImage = (id: number) => send<PodcastEpisode>('DELETE', `/api/cm/podcasts/episodes/${id}/image`)
export const deleteTranscript = (id: number) => send<PodcastEpisode>('DELETE', `/api/cm/podcasts/episodes/${id}/transcript`)
/** Écoute avant publication (session du site). */
export const privateAudioUrl = (id: number) => `/api/cm/podcasts/episodes/${id}/audio`

/** Envoi d'octets bruts (image, transcription, morceau du son), avec trois nouvelles tentatives sur erreur réseau ou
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

/** Envoie le fichier son d'un épisode créé avec `source.kind = upload`, morceau par morceau (reprend où le serveur en
 *  est), puis lance sa préparation. `onProgress` : part envoyée (0 à 1). */
export async function uploadEpisodeFile(ep: PodcastEpisode, file: File, onProgress?: (p: number) => void): Promise<PodcastEpisode> {
  const up = ep.upload
  if (!up) throw new ApiError(409, t('Cet épisode n’attend plus de fichier.'))
  for (let i = Math.floor(up.received_bytes / up.part_size); i < up.part_count; i++) {
    await putBytes(`/api/cm/podcasts/episodes/${ep.id}/parts/${i}`, file.slice(i * up.part_size, (i + 1) * up.part_size))
    onProgress?.((i + 1) / up.part_count)
  }
  return completeEpisode(ep.id)
}
