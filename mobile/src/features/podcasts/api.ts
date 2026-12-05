// Podcasts par flux RSS : appels à /api/cm/podcasts (contrat : api/src/routers/cm_podcast.py, docs/CM_ROUTINES.md §13).
// Le son d'un épisode part par morceaux lus un par un dans le fichier (jamais tout le fichier en mémoire).
import { File } from 'expo-file-system'
import { ApiError, call } from '../../lib/http'
import { putBytes } from '../../lib/upload'
import { t } from '../../lib/i18n'
import type { DirectoryId, PodcastEpisode, PodcastShow, PodcastStats } from '../../core/podcast.ts'
import { partsToSend, sentShare, type EpisodeInput, type ShowInput } from './logic.ts'

export type { PodcastEpisode, PodcastShow, PodcastStats } from '../../core/podcast.ts'
export type { EpisodeInput, ShowInput } from './logic.ts'

export type ShowWithEpisodes = PodcastShow & { episodes: PodcastEpisode[] }
export type ShowStats = PodcastStats & { show: { id: number; title: string; slug: string; image_url: string | null } }

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

/** `?org_id=…&…` de l'espace affiché (null : le mien). */
const scope = (org: number | null, extra: Record<string, number> = {}) => {
  const p = new URLSearchParams()
  if (org != null) p.set('org_id', String(org))
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const getShows = (org: number | null) => call<PodcastShow[]>(`/api/cm/podcasts${scope(org)}`)
export const getShow = (id: number) => call<ShowWithEpisodes>(`/api/cm/podcasts/${id}`)
export const createShow = (body: ShowInput) => send<PodcastShow>('POST', '/api/cm/podcasts', body)
export const updateShow = (id: number, body: ShowInput) => send<PodcastShow>('PATCH', `/api/cm/podcasts/${id}`, body)
/** Adresse de l'émission sur une plateforme (null : l'effacer). */
export const saveListing = (id: number, directory: DirectoryId, url: string | null) =>
  updateShow(id, { listings: { [directory]: url } })
export const getAllStats = (org: number | null, days: number) =>
  call<{ days: number; shows: ShowStats[] }>(`/api/cm/podcasts/stats${scope(org, { days })}`)

/** Image de l'émission (`uri` de la galerie, JPEG ou PNG déjà contrôlé) ; l'émission revient avec son `image_url`. */
export async function putShowImage(id: number, uri: string, mime: string): Promise<PodcastShow> {
  const bytes = await new File(uri).bytes()
  const show = await putBytes<PodcastShow>(`/api/cm/podcasts/${id}/image`, bytes, mime || 'image/jpeg')
  return show ?? await getShow(id)
}

export const createEpisode = (showId: number, body: EpisodeInput) =>
  send<PodcastEpisode>('POST', `/api/cm/podcasts/${showId}/episodes`, body)
export const completeEpisode = (id: number) => send<PodcastEpisode>('POST', `/api/cm/podcasts/episodes/${id}/complete`)

/** Envoie le fichier `uri` d'un épisode créé avec `source.kind = upload`, en reprenant où le serveur en est
 *  (`ep.upload.received_bytes`), puis lance sa préparation. `onProgress` : part envoyée (0 à 1). */
export async function uploadEpisodeFile(ep: PodcastEpisode, uri: string, onProgress?: (share: number) => void,
  isCancelled: () => boolean = () => false): Promise<PodcastEpisode> {
  const up = ep.upload
  if (!up) throw new ApiError(409, t('Cet épisode n’attend plus de fichier.'))
  const handle = new File(uri).open()
  try {
    for (const p of partsToSend(up)) {
      if (isCancelled()) throw new ApiError(0, t('Envoi annulé.'))
      handle.offset = p.start
      const bytes = await handle.readBytes(p.length)
      await putBytes(`/api/cm/podcasts/episodes/${ep.id}/parts/${p.index}`, bytes)
      onProgress?.(sentShare(p, up.size))
    }
  } finally {
    handle.close()
  }
  return completeEpisode(ep.id)
}
