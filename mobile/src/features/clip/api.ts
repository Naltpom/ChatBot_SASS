// Clip Maker (Proto Cut) : appels à /api/cm/admin/proto-cut/… pour qui a l'app Clip (contrat : docs/PROTO_CUT.md,
// « Accès et limites »). Les projets passent par la session normale ; seuls les réglages globaux, leurs essais et les
// dépenses, réservés aux admins de CM, passent par la re-vérification (adminCall). Un écran ne l'appelle jamais lui-même.
import { call } from '../../lib/http'
import { t } from '../../lib/i18n'
import { adminCall, adminError } from '../admin/stepup'
import { CLIP_BASE, derushPath } from '../../core/clip.ts'
import type { derushBody } from '../../core/clip-derush.ts'
import { twitchAccountsPath, twitchOAuthPath } from '../../core/api-paths.ts'
import type { TwitchAccounts } from '../../core/twitch.ts'
import { twitchClipJobsPath, twitchClipsPath, twitchStoragePath, twitchVideoJobsPath, twitchVideosPath } from '../../core/clip-twitch.ts'
import type {
  TwitchClip, TwitchClipJobs, TwitchClipJobsBody, TwitchPage, TwitchPeriod, TwitchStorage, TwitchStorageAccount, TwitchVideo, TwitchVodJobBody,
} from '../../core/clip-twitch.ts'
import type {
  Box, Candidate, Clip, Composition, Costs, DerushResult, Job, JobSummary, LaunchSettings, Options, SearchItem, SearchQuery, Settings, Source,
  Status, SuggestCost, Template, Transcript, TrackResult, Word,
} from '../../core/clip.ts'

export type * from '../../core/clip.ts'

const seg = (s: string) => encodeURIComponent(s)
const get = <T>(path: string) => call<T>(`${CLIP_BASE}${path}`)
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(`${CLIP_BASE}${path}`, { method, body: body === undefined ? undefined : JSON.stringify(body) })
const adminGet = <T>(path: string) => adminCall(() => get<T>(path))
const adminSend = <T>(method: string, path: string, body?: unknown) => adminCall(() => send<T>(method, path, body))
const qs = (o: Record<string, string>) => Object.entries(o).map(([k, v]) => `${seg(k)}=${seg(v)}`).join('&')

/** Message d'une erreur d'un appel, tel que l'API l'écrit (limites, droits) ; la personne a fermé la fenêtre de
 *  vérification des réglages : invitation à réessayer. */
export const clipError = (e: unknown): string => adminError(e) || t('Vérification annulée : touchez « Réessayer ».')

export const getStatus = () => get<Status>('/status')
/** Réglages complets pour un admin de CM (`isAdminSettings`), valeurs du lancement, droits et limites pour tous. */
export const getSettings = () => get<LaunchSettings>('/settings')
export const saveSettings = (patch: Partial<Settings> & { anthropic_key?: string; cookies?: string; proxy?: string; pc_token?: string }) =>
  adminSend<Settings>('PUT', '/settings', patch)
export const testPc = () => adminSend<{ ok: boolean; error?: string; yt_dlp?: string; missing?: string[] }>('POST', '/settings/test-pc')
export const testKey = () => adminSend<{ ok: boolean; error?: string; model?: string; name?: string }>('POST', '/settings/test-key')

export const search = (s: SearchQuery) =>
  get<{ items: SearchItem[] }>(`/search?${qs({ q: s.q, sort: s.sort, cc: String(s.cc), duration: s.duration, upload: s.upload })}`)
/** Vidéos populaires du moment (API YouTube, avec la chaîne connectée dans cm). */
export const trending = (region: string, category = '0', longOnly = true) =>
  get<{ items: SearchItem[] }>(`/trending?${qs({ region, category, long_only: String(longOnly) })}`)
/** Idées de consignes pour Claude d'après la fiche de la vidéo. */
export const suggest = (source: Source, jobId?: string) =>
  send<{ items: { label: string; instruction: string }[]; cost: SuggestCost }>('POST', '/suggestions', { source, job_id: jobId })
export const getCosts = () => adminGet<Costs>('/costs')
export const probe = (url: string) => send<Source>('POST', '/probe', { url })

export const listJobs = () => get<{ items: JobSummary[] }>('/jobs')
export const getJob = (id: string) => get<Job>(`/jobs/${seg(id)}`)
export const getTranscript = (id: string) => get<Transcript>(`/jobs/${seg(id)}/transcript`)
export const createJob = (body: Partial<Options> & { url?: string; upload_id?: string; source?: Source; cost_ids?: string[] }) =>
  send<Job>('POST', '/jobs', body)
export const deleteJob = (id: string) => send<{ ok: boolean }>('DELETE', `/jobs/${seg(id)}`)
export const retryJob = (id: string) => send<Job>('POST', `/jobs/${seg(id)}/retry`)
export const reanalyze = (id: string, o: Partial<Options>) => send<Job>('POST', `/jobs/${seg(id)}/analyze`, o)
export const addClip = (id: string, c: Partial<Clip>) => send<Job>('POST', `/jobs/${seg(id)}/clips`, c)
export const editClip = (id: string, cid: string, c: Partial<Clip>) => send<Job>('PATCH', `/jobs/${seg(id)}/clips/${seg(cid)}`, c)
export const deleteClip = (id: string, cid: string) => send<Job>('DELETE', `/jobs/${seg(id)}/clips/${seg(cid)}`)

export const saveDraft = (id: string, clips: Partial<Clip>[]) => send<Job>('PUT', `/jobs/${seg(id)}/draft`, { clips })
export const finalize = (id: string, clips: Partial<Clip>[]) => send<Job>('POST', `/jobs/${seg(id)}/finalize`, { clips })
export const reopenReview = (id: string) => send<Job>('POST', `/jobs/${seg(id)}/review`)
export const getWords = (id: string) => get<{ words: Word[] }>(`/jobs/${seg(id)}/words`)
/** Valide UN clip du studio : enregistré puis créé tout de suite. */
export const validateClip = (id: string, cid: string, clip: Partial<Clip>, clips: Partial<Clip>[]) =>
  send<Job>('POST', `/jobs/${seg(id)}/clips/${seg(cid)}/validate`, { clip, clips })
export const templates = () => get<{ items: Template[] }>('/templates')
export const clipTemplate = (id: string, cid: string, name: string) =>
  send<{ composition: Composition }>('POST', `/jobs/${seg(id)}/clips/${seg(cid)}/template`, { name })
export const clipMontage = (id: string, cid: string, instructions = '') =>
  send<{ composition: Composition; cost: SuggestCost }>('POST', `/jobs/${seg(id)}/clips/${seg(cid)}/montage`, { instructions })
export const trackZone = (id: string, body: { t: number; box: Box; start: number; end: number }) =>
  send<TrackResult>('POST', `/jobs/${seg(id)}/track`, body)
export const detect = (id: string, body: { t?: number | null; start: number; end: number }) =>
  send<{ items: Candidate[] }>('POST', `/jobs/${seg(id)}/detect`, body)
/** Coupes du dérush d'une plage, sans rien enregistrer : le studio les envoie ensuite avec le brouillon. */
export const derush = (id: string, body: ReturnType<typeof derushBody>) =>
  call<DerushResult>(derushPath(id), { method: 'POST', body: JSON.stringify(body) })
export const clipScheduled = (id: string, cid: string, body: { post_id: number; at: string; accounts: string[] }) =>
  send<Job>('POST', `/jobs/${seg(id)}/clips/${seg(cid)}/scheduled`, body)

/** Chaînes Twitch de la personne (docs/CM.md, « Twitch ») : session normale, accès de Clip Maker. */
export const getTwitchAccounts = () => call<TwitchAccounts>(twitchAccountsPath())
export const startTwitchOAuth = () => call<{ authorize_url: string }>(twitchOAuthPath('start'), { method: 'POST' })
export const disconnectTwitch = (id: number) => call<{ ok: boolean }>(twitchAccountsPath(id), { method: 'DELETE' })

/** Twitch dans Clip Maker : clips de la chaîne, streams, projets depuis des clips ou un passage, copies des streams. */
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
