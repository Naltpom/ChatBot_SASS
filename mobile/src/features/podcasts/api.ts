// Podcasts par flux RSS : appels à /api/cm/podcasts (contrat : api/src/routers/cm_podcast.py, docs/CM_ROUTINES.md §13).
// Le son d'un épisode part par morceaux lus un par un dans le fichier (jamais tout le fichier en mémoire).
import { File, Paths, type FileHandle } from 'expo-file-system'
import { ApiError, call } from '../../lib/http'
import { putBytes } from '../../lib/upload'
import { t } from '../../lib/i18n'
import type { DirectoryId, PodcastEpisode, PodcastShow, PodcastStats } from '../../core/podcast.ts'
import {
  UPLOAD_CANCELLED, UPLOAD_OUT_OF_SYNC, UPLOAD_RESELECT, UPLOAD_UNREADABLE, resumePlan, sentShare, type EpisodeInput, type ShowInput,
} from './logic.ts'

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
export const getEpisode = (id: number) => call<PodcastEpisode>(`/api/cm/podcasts/episodes/${id}`)
export const completeEpisode = (id: number) => send<PodcastEpisode>('POST', `/api/cm/podcasts/episodes/${id}/complete`)

const unreadable = () => new ApiError(0, t(UPLOAD_RESELECT), { code: UPLOAD_UNREADABLE })

/** Ouvre le fichier choisi ; un fournisseur Android qui refuse l'accès direct est lu depuis une copie dans le cache
 *  (`temp`, à effacer après l'envoi). */
async function openPicked(uri: string): Promise<{ file: File; handle: FileHandle; temp: File | null }> {
  try {
    const file = new File(uri)
    return { file, handle: file.open(), temp: null }
  } catch { /* copie ci-dessous */ }
  const temp = new File(Paths.cache, `podcast-envoi-${Date.now()}`)
  try {
    await new File(uri).copy(temp)
    return { file: temp, handle: temp.open(), temp }
  } catch {
    removeQuietly(temp)
    throw unreadable()
  }
}

function removeQuietly(f: File) {
  try { if (f.exists) f.delete() } catch { /* cache vidé par le système */ }
}

/** Envoie le fichier `uri` d'un épisode créé avec `source.kind = upload`, en reprenant où le serveur en est (épisode
 *  relu avant d'envoyer), puis lance sa préparation. `onProgress` : part envoyée (0 à 1). Un épisode qui n'attend plus
 *  de fichier revient tel quel. */
export async function uploadEpisodeFile(ep: PodcastEpisode, uri: string, onProgress?: (share: number) => void,
  isCancelled: () => boolean = () => false): Promise<PodcastEpisode> {
  const current = await getEpisode(ep.id)
  const plan = resumePlan(current)
  if (plan.kind === 'nothing') return current
  if (plan.kind === 'refused') throw new ApiError(409, t(plan.error))
  const up = plan.upload
  onProgress?.(plan.share)
  if (plan.parts.length) {
    const { file, handle, temp } = await openPicked(uri)
    try {
      if (file.size !== up.size) throw unreadable()
      for (const p of plan.parts) {
        if (isCancelled()) throw new ApiError(0, t('Envoi annulé.'), { code: UPLOAD_CANCELLED })
        let bytes: Uint8Array
        try {
          handle.offset = p.start
          bytes = await handle.readBytes(p.length)
        } catch {
          throw unreadable()
        }
        const ended = await putBytes(`/api/cm/podcasts/episodes/${ep.id}/parts/${p.index}`, bytes).then(() => null, e => outOfSync(ep.id, e))
        if (ended) return ended
        onProgress?.(sentShare(p, up.size))
      }
    } finally {
      try { handle.close() } catch { /* déjà fermé */ }
      if (temp) removeQuietly(temp)
    }
  }
  // Une réponse perdue après un /complete reçu laisse l'épisode en préparation : l'envoi a abouti.
  return await completeEpisode(ep.id).catch(e => outOfSync(ep.id, e))
}

/** 409 d'un morceau ou de /complete : épisode relu ; il n'attend plus de fichier, il revient tel quel ; il en attend
 *  encore (morceaux dans le désordre, fichier incomplet), l'erreur part avec UPLOAD_OUT_OF_SYNC pour être reprise. */
async function outOfSync(id: number, e: unknown): Promise<PodcastEpisode> {
  if (!(e instanceof ApiError) || e.status !== 409) throw e
  const after = await getEpisode(id).catch(() => null)
  if (after && after.audio_state !== 'receiving') return after
  throw after ? new ApiError(409, e.message, { ...e.data, code: UPLOAD_OUT_OF_SYNC }) : e
}
