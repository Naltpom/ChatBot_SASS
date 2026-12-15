// Émission de podcast (compte de la plateforme podcast) : appels à /api/cm/podcasts et /api/cm/podcast/accounts
// (contrat : docs/CM_ROUTINES.md §13). Un épisode naît d'une publication ; ici on le modifie ou le retire du flux.
import { File } from 'expo-file-system'
import { call } from '../../../../lib/http'
import { putBytes } from '../../../../lib/upload'
import type { DirectoryId, PodcastEpisode, PodcastShow, PodcastStats } from '../../../../core/apps/content/composer/podcast.ts'
import type { EpisodeInput, ShowInput } from './logic.ts'

export type { PodcastEpisode, PodcastShow, PodcastStats } from '../../../../core/apps/content/composer/podcast.ts'
export type { EpisodeInput, ShowInput } from './logic.ts'

export type ShowWithEpisodes = PodcastShow & { episodes: PodcastEpisode[] }

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

const orgQuery = (org: number | null) => (org != null ? `?org_id=${org}` : '')

export const getShow = (id: number) => call<ShowWithEpisodes>(`/api/cm/podcasts/${id}`)
/** Aperçu du flux : XML servi aux plateformes et ce qui manque encore pour s'y inscrire. */
export interface FeedPreview {
  feed_url: string; xml: string; last_build: string | null; missing: string[]; published: number; scheduled: number
}
export const getFeedPreview = (id: number) => call<FeedPreview>(`/api/cm/podcasts/${id}/feed-preview`)
/** Nouvelle émission : toujours dans mon tiroir (l'API refuse un tiroir partagé). */
export const createShow = (body: ShowInput) => send<PodcastShow>('POST', '/api/cm/podcasts', { ...body, org_id: null })
/** Réglages de l'émission : propriétaire seulement (403 sinon). */
export const updateShow = (id: number, body: ShowInput) => send<PodcastShow>('PATCH', `/api/cm/podcasts/${id}`, body)
/** Adresse de l'émission sur une plateforme (null : l'effacer). */
export const saveListing = (id: number, directory: DirectoryId, url: string | null) =>
  updateShow(id, { listings: { [directory]: url } })
/** Écoutes de l'émission sur `days` jours : par jour, par appli, par épisode. */
export const getShowStats = (id: number, days: number) => call<PodcastStats>(`/api/cm/podcasts/${id}/stats?days=${days}`)

/** Émission déconnectée reconnectée par son propriétaire (tiroir du compte : null = le mien). */
export const reconnectShow = (org: number | null, id: number) =>
  send<unknown>('POST', `/api/cm/podcast/accounts/${id}/reconnect${orgQuery(org)}`)

/** Image de l'émission (`uri` de la galerie, JPEG ou PNG déjà contrôlé) ; l'émission revient avec son `image_url`. */
export async function putShowImage(id: number, uri: string, mime: string): Promise<PodcastShow> {
  const bytes = await new File(uri).bytes()
  const show = await putBytes<PodcastShow>(`/api/cm/podcasts/${id}/image`, bytes, mime || 'image/jpeg')
  return show ?? await getShow(id)
}

export const updateEpisode = (id: number, body: EpisodeInput) => send<PodcastEpisode>('PATCH', `/api/cm/podcasts/episodes/${id}`, body)
/** Retiré du flux : son guid n'est jamais réutilisé. */
export const removeEpisode = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/podcasts/episodes/${id}`)
