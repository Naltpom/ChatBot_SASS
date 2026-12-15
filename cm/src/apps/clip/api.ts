// Clip Maker (/clip-maker) : appels à /api/cm/admin/proto-cut/… pour qui a l'app Clip, réglages et dépenses réservés
// aux admins de CM (contrat : docs/PROTO_CUT.md). Prototype à part : rien d'autre dans cm n'utilise ces appels.
import { call } from '../../lib/api.ts'
import { CLIP_BASE, IMPORT_MAX_FAILS, clipFilePath, derushPath, importRetryDelay, proxyPath, thumbPath } from '../../core/apps/clip/jobs/clip.ts'
import type {
  Box, Candidate, Clip, Composition, Costs, DerushResult, Job, JobSummary, LaunchSettings, Options, SearchItem, SearchQuery, Settings, Source, Status,
  SuggestCost, Template, Transcript, TrackResult, UploadStart, UploadState,
} from '../../core/apps/clip/jobs/clip.ts'
import type { derushBody } from '../../core/apps/clip/editor/clip-derush.ts'
import { twitchClipJobsPath, twitchClipsPath, twitchStoragePath, twitchVideoJobsPath, twitchVideosPath } from '../../core/apps/clip/jobs/clip-twitch.ts'
import type {
  TwitchClip, TwitchClipJobs, TwitchClipJobsBody, TwitchPage, TwitchPeriod, TwitchStorage, TwitchStorageAccount, TwitchVideo, TwitchVodJobBody,
} from '../../core/apps/clip/jobs/clip-twitch.ts'

export type * from '../../core/apps/clip/jobs/clip.ts'

const BASE = CLIP_BASE
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(`${BASE}${path}`, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export const getStatus = () => call<Status>(`${BASE}/status`)
/** Réglages complets pour un admin de CM (`isAdminSettings`), valeurs du lancement, droits et limites pour tous. */
export const getSettings = () => call<LaunchSettings>(`${BASE}/settings`)
export const saveSettings = (patch: Partial<Settings> & { anthropic_key?: string; cookies?: string; proxy?: string; pc_token?: string }) =>
  send<Settings>('PUT', '/settings', patch)
export const testPc = () => send<{ ok: boolean; error?: string; yt_dlp?: string; missing?: string[] }>('POST', '/settings/test-pc')
export const testKey = () => send<{ ok: boolean; error?: string; model?: string; name?: string }>('POST', '/settings/test-key')

export const search = (s: SearchQuery) =>
  call<{ items: SearchItem[] }>(`${BASE}/search?${new URLSearchParams({ q: s.q, sort: s.sort, cc: String(s.cc), duration: s.duration, upload: s.upload })}`)
/** Vidéos populaires du moment (API YouTube, avec la chaîne connectée dans cm). */
export const trending = (region: string, category = '0', longOnly = true) =>
  call<{ items: SearchItem[] }>(`${BASE}/trending?${new URLSearchParams({ region, category, long_only: String(longOnly) })}`)
/** Idées de consignes pour Claude d'après la fiche de la vidéo (titre, description, chapitres, miniature). */
export const suggest = (source: Source, jobId?: string) =>
  send<{ items: { label: string; instruction: string }[]; cost: SuggestCost }>('POST', '/suggestions', { source, job_id: jobId })
export const getCosts = () => call<Costs>(`${BASE}/costs`)
export const probe = (url: string) => send<Source>('POST', '/probe', { url })

export const listJobs = () => call<{ items: JobSummary[] }>(`${BASE}/jobs`)
export const getJob = (id: string) => call<Job>(`${BASE}/jobs/${id}`)
export const getTranscript = (id: string) => call<Transcript>(`${BASE}/jobs/${id}/transcript`)
export const createJob = (body: Partial<Options> & { url?: string; upload_id?: string; source?: Source; cost_ids?: string[] }) => send<Job>('POST', '/jobs', body)
export const deleteJob = (id: string) => send<{ ok: boolean }>('DELETE', `/jobs/${id}`)
export const retryJob = (id: string) => send<Job>('POST', `/jobs/${id}/retry`)
export const reanalyze = (id: string, o: Partial<Options>) => send<Job>('POST', `/jobs/${id}/analyze`, o)
export const addClip = (id: string, c: Partial<Clip>) => send<Job>('POST', `/jobs/${id}/clips`, c)
export const editClip = (id: string, cid: string, c: Partial<Clip>) => send<Job>('PATCH', `/jobs/${id}/clips/${cid}`, c)
export const deleteClip = (id: string, cid: string) => send<Job>('DELETE', `/jobs/${id}/clips/${cid}`)

export const saveDraft = (id: string, clips: Partial<Clip>[]) => send<Job>('PUT', `/jobs/${id}/draft`, { clips })
export const finalize = (id: string, clips: Partial<Clip>[]) => send<Job>('POST', `/jobs/${id}/finalize`, { clips })
export const reopenReview = (id: string) => send<Job>('POST', `/jobs/${id}/review`)
export const getWords = (id: string) => call<{ words: [string, number, number][] }>(`${BASE}/jobs/${id}/words`)
export const proxyUrl = proxyPath
export const fileUrl = clipFilePath
export const templates = () => call<{ items: Template[] }>(`${BASE}/templates`)
export const clipTemplate = (id: string, cid: string, name: string) =>
  send<{ composition: Composition }>('POST', `/jobs/${id}/clips/${cid}/template`, { name })
export const clipMontage = (id: string, cid: string, instructions = '') =>
  send<{ composition: Composition; cost: SuggestCost }>('POST', `/jobs/${id}/clips/${cid}/montage`, { instructions })
/** Valide UN clip de l'éditeur : enregistré puis créé tout de suite (l'éditeur reste ouvert). */
export const validateClip = (id: string, cid: string, clip: Partial<Clip>, clips: Partial<Clip>[]) =>
  send<Job>('POST', `/jobs/${id}/clips/${cid}/validate`, { clip, clips })
export const trackZone = (id: string, body: { t: number; box: Box; start: number; end: number }) =>
  send<TrackResult>('POST', `/jobs/${id}/track`, body)
export const detect = (id: string, body: { t?: number | null; start: number; end: number }) =>
  send<{ items: Candidate[] }>('POST', `/jobs/${id}/detect`, body)
export const clipScheduled = (id: string, cid: string, body: { post_id: number; at: string; accounts: string[] }) =>
  send<Job>('POST', `/jobs/${id}/clips/${cid}/scheduled`, body)
/** Coupes du dérush d'une plage, sans rien enregistrer : le studio les envoie ensuite avec le brouillon. */
export const derush = (id: string, body: ReturnType<typeof derushBody>) =>
  call<DerushResult>(derushPath(id), { method: 'POST', body: JSON.stringify(body) })
export const thumbUrl = thumbPath

/** Twitch (chaînes de la personne) : clips de la chaîne, streams, projets depuis des clips ou un passage, copies des streams. */
export const twitchClips = (account_id: number, period: TwitchPeriod, after?: string | null) =>
  call<TwitchPage<TwitchClip>>(twitchClipsPath({ account_id, period, after }))
export const twitchVideos = (account_id: number, after?: string | null) => call<TwitchPage<TwitchVideo>>(twitchVideosPath({ account_id, after }))
export const createTwitchClipJobs = (body: TwitchClipJobsBody) =>
  call<TwitchClipJobs>(twitchClipJobsPath(), { method: 'POST', body: JSON.stringify(body) })
export const createTwitchVodJob = (videoId: string, body: TwitchVodJobBody) =>
  call<Job>(twitchVideoJobsPath(videoId), { method: 'POST', body: JSON.stringify(body) })
export const twitchStorage = () => call<TwitchStorage>(twitchStoragePath())
export const setTwitchFetch = (accountId: number, fetch: boolean) =>
  call<TwitchStorageAccount>(twitchStoragePath(accountId), { method: 'PUT', body: JSON.stringify({ fetch }) })

/** Import d'un fichier par morceaux (le nginx de cm limite chaque requête à 10 Mo). Une coupure (réseau, redémarrage du
 *  serveur pendant une mise à jour) ne perd rien : on attend que le serveur revienne (jusqu'à ~5 min), on lui demande
 *  combien d'octets il a reçus, et on reprend de là. `onWait` dit à la page que l'import patiente. */
export async function upload(file: File, onProgress: (done: number, total: number) => void, signal?: AbortSignal,
                             onWait?: (waiting: boolean) => void): Promise<string> {
  const { upload_id, chunk } = await send<UploadStart>('POST', '/uploads', { name: file.name, size: file.size })
  let offset = 0
  let fails = 0
  while (offset < file.size) {
    if (signal?.aborted) throw new Error('Import annulé.')
    try {
      const part = file.slice(offset, offset + chunk)
      await call(`${BASE}/uploads/${upload_id}?offset=${offset}`, { method: 'PUT', body: part, headers: { 'Content-Type': 'application/octet-stream' }, signal })
      offset += part.size
      fails = 0
      onWait?.(false)
      onProgress(offset, file.size)
    } catch (e) {
      if (signal?.aborted || ++fails > IMPORT_MAX_FAILS) throw e
      onWait?.(true)
      await new Promise(r => setTimeout(r, importRetryDelay(fails)))
      try { offset = (await call<UploadState>(`${BASE}/uploads/${upload_id}`)).received } catch { /* serveur encore absent */ }
    }
  }
  return upload_id
}
