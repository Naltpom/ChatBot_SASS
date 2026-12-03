// Proto Cut (/admin/proto-cut) : appels à /api/cm/admin/proto-cut/… (superadmins ; contrat dans
// api/src/protocut/router.py). Prototype à part : rien d'autre dans cm n'utilise ces appels.
import { call, send as sendApi } from '../api'

export const BASE = '/api/cm/admin/proto-cut'
/** `send` du site, chemin relatif à BASE. */
const send = <T>(method: string, path: string, body?: unknown) => sendApi<T>(method, `${BASE}${path}`, body)

export type Style = 'karaoke' | 'pop' | 'sobre'
export type Layout = 'auto' | 'center' | 'left' | 'right' | 'blur' | 'fixed' | 'track' | 'compose'
export type Shape = 'rect' | 'round' | 'circle' | 'free'
export type Effect = 'cut' | 'fade' | 'slide' | 'pop'
export interface Box { x: number; y: number; w: number; h: number }
/** Calque d'une mise en page « compose » (api/src/protocut/compose.py) : zone `src` de la source posée en `dst` sur
 *  l'image verticale (parts 0-1) ; suivi = centres [t absolu, cx, cy] ; fenêtre `start`/`end` en s depuis le début du moment. */
export interface Layer {
  id: string; name: string; src: Box; dst: Box; shape: Shape; border: boolean; border_color: string
  /** points : [t absolu, cx, cy] ou [t, cx, cy, w, h] (taille suivie, en parts). */
  track: { t: number; points: number[][]; quality?: number; method?: string } | null
  start: number | null; end: number | null; enter: Effect; exit: Effect
  /** > 1 : resserre la zone prise (zoom), < 1 : l'élargit. */
  zoom?: number
  /** La zone prise suit la taille de l'élément suivi (il garde la même taille à l'écran). */
  follow_size?: boolean
  /** Forme « free » : contour [x, y] en parts DE LA PLACE (dst), tracé à main levée. */
  path?: [number, number][]
}
/** Ce qui bouge dans le moment (POST /jobs/{id}/detect). */
export interface Candidate { kind: 'face' | 'person' | 'motion'; label: string; t: number; box: Box; score: number; motion?: number }
export interface Composition {
  score?: number; advice?: string[]
  template: string; background: { type: 'blur' | 'fill' | 'color'; color: string }; layers: Layer[]
  reason?: string; by?: string
}
export type StepName = 'source' | 'download' | 'transcribe' | 'analyze' | 'render'
export type JobStatus = 'queued' | 'running' | 'done' | 'error' | 'interrupted' | 'review'

export interface Settings {
  model: string; model_suggest: string; model_montage: string; montage_auto: boolean; effort: string; whisper_model: string; language: string; max_source_min: number
  clips: number; min_sec: number; max_sec: number; style: Style; layout: Layout; instructions: string
  review: boolean; sub_bottom: number; sub_side: number; hook_top: number
  has_key: boolean; key_hint: string | null; has_cookies: boolean; has_proxy: boolean
  pc_url: string; pc_always: boolean; has_pc_token: boolean
  models: string[]; whisper_models: string[]
}
export interface Status { tools: Record<string, boolean>; ready: boolean; disk: { free_gb: number; total_gb: number } | null; dir: string }
export interface SearchItem { id: string; url: string; title: string | null; channel: string | null; duration: number | null; views: number | null; thumbnail: string; license: string | null; published_at?: string | null }
export interface Peak { t: number; value: number }
export interface Source {
  kind: 'url' | 'upload'; url?: string; id?: string; extractor?: string; title?: string | null; channel?: string | null
  duration?: number | null; views?: number | null; likes?: number | null; comments?: number | null; upload_date?: string | null
  license?: string | null; language?: string | null; thumbnail?: string | null
  heatmap?: [number, number, number][]; peaks?: Peak[]; chapters?: { start: number; end: number; title: string }[]
  description?: string; tags?: string[]; file_name?: string
}
export interface Options {
  review?: boolean
  clips: number; min_sec: number; max_sec: number; style: Style; layout: Layout
  language?: string; whisper_model?: string; model?: string; instructions?: string
  /** « ai » : chaque clip arrive monté par l'IA ; « simple » : clips seulement (montage à la demande). */
  montage?: 'ai' | 'simple'; montage_instructions?: string
}
/** Notes d'un moment (0-100) : accroche, rythme, chute, émotion, partage… (api/src/protocut/analyze.py). */
export interface ClipScores { hook?: number; flow?: number; payoff?: number; emotion?: number; share?: number; trend?: number; why?: string; estimated?: boolean }
export type PlatformId = 'tiktok' | 'reels' | 'shorts'
/** Indicateurs par réseau (api/src/protocut/kpis.py) : adéquation, vues estimées (fourchette), conseils. */
export interface Kpis {
  platforms?: { id: PlatformId; fit: number; why?: string }[]
  views?: Partial<Record<PlatformId, { low: number; mid: number; high: number }>>
  basis?: string; confidence?: string; advice?: string[]
  duration_ok?: Partial<Record<PlatformId, { ok: boolean; ideal: [number, number]; max: number; note: string }>>
  score?: { moment: number; montage: number; combined: number }
}
export interface MontageCheck { ok: boolean; points: number; max: number; note: string }
export interface MontageKpi { score: number; details?: Record<string, MontageCheck | { score: number | null; advice: string[] }>; advice?: string[] }
export interface Clip {
  id: string; start: number; end: number; title: string; hook: string; reason: string; score: number | null
  caption: string; hashtags: string[]; status: 'draft' | 'todo' | 'running' | 'done' | 'error'; error?: string | null
  crop_x?: number; target?: { t: number; x: number; y: number; w?: number; h?: number }; sub_bottom?: number; hook_top?: number
  composition?: Composition | null
  scores?: ClipScores; advice?: string[]; kpis?: Kpis; montage_kpi?: MontageKpi; validated_at?: number
  /** Programmé dans le planning de cm (« Programmer les clips »). */
  scheduled?: { post_id: number; at: string; accounts: string[] }
  style?: Style; layout?: Layout; size?: number; shots?: number | null; manual?: boolean; rendered_at?: number
}
export interface Step { status: 'todo' | 'running' | 'done' | 'error'; progress: number; detail?: string; started_at?: number; ended_at?: number }
export interface Job {
  id: string; created_at: number; updated_at: number; status: JobStatus; step: StepName; message: string | null; error: string | null
  steps: Record<StepName, Step>; source: Source; options: Options; clips: Clip[]; progress: number; has_thumb: boolean
  analysis: { by: 'claude' | 'auto'; summary: string | null; model: string | null; auto?: boolean; max_clips?: number } | null
  usage: { model: string; input_tokens: number; output_tokens: number; cache_read: number } | null
  media?: { width: number; height: number; duration: number; has_audio: boolean }; language?: string; words?: number
  costs?: CostSummary; resumes?: number
  render_active?: boolean
}
export interface JobSummary {
  id: string; created_at: number; status: JobStatus; step: StepName; message: string | null; title: string | null
  channel: string | null; duration: number | null; thumbnail: string | null; has_thumb: boolean; clips: number; done: number; progress: number
  url?: string | null; video_id?: string | null
}
export interface Segment { s: number; e: number; t: string }
/** Dépenses de Claude (api/src/protocut/costs.py), en dollars. */
export interface CostSummary {
  usd: number; calls: number
  by_model: Record<string, { usd: number; calls: number; input: number; output: number }>
  by_tool: Record<string, { usd: number; calls: number }>
}
export interface Costs { total: CostSummary; tools: Record<string, string>; days: Record<string, number>; jobs: (CostSummary & { id: string; title: string | null })[] }
export interface SuggestCost { id: string; usd: number; model: string }

export const getStatus = () => call<Status>(`${BASE}/status`)
export const getSettings = () => call<Settings>(`${BASE}/settings`)
export const saveSettings = (patch: Partial<Settings> & { anthropic_key?: string; cookies?: string; proxy?: string; pc_token?: string }) =>
  send<Settings>('PUT', '/settings', patch)
export const testPc = () => send<{ ok: boolean; error?: string; yt_dlp?: string; missing?: string[] }>('POST', '/settings/test-pc')
export const testKey = () => send<{ ok: boolean; error?: string; model?: string; name?: string }>('POST', '/settings/test-key')

export interface SearchQuery { q: string; sort: 'views' | 'relevance' | 'date'; cc: boolean; duration: 'any' | 'short' | 'medium' | 'long'; upload: 'any' | 'today' | 'week' | 'month' | 'year' }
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
export const getTranscript = (id: string) => call<{ language: string; duration: number; model: string; segments: Segment[] }>(`${BASE}/jobs/${id}/transcript`)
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
export const proxyUrl = (id: string) => `${BASE}/jobs/${id}/proxy.mp4`
export const fileUrl = (id: string, cid: string, name: 'clip.mp4' | 'poster.jpg' | 'hyperframes.zip', v?: number) =>
  `${BASE}/jobs/${id}/clips/${cid}/${name}${v ? `?v=${Math.round(v)}` : ''}`
export const templates = () => call<{ items: { id: string; label: string }[] }>(`${BASE}/templates`)
export const clipTemplate = (id: string, cid: string, name: string) =>
  send<{ composition: Composition }>('POST', `/jobs/${id}/clips/${cid}/template`, { name })
export const clipMontage = (id: string, cid: string, instructions = '') =>
  send<{ composition: Composition; cost: SuggestCost }>('POST', `/jobs/${id}/clips/${cid}/montage`, { instructions })
/** Valide UN clip de l'éditeur : enregistré puis créé tout de suite (l'éditeur reste ouvert). */
export const validateClip = (id: string, cid: string, clip: Partial<Clip>, clips: Partial<Clip>[]) =>
  send<Job>('POST', `/jobs/${id}/clips/${cid}/validate`, { clip, clips })
export const trackZone = (id: string, body: { t: number; box: Box; start: number; end: number }) =>
  send<{ points: number[][]; window: [number, number] | null; quality?: number; method?: string }>('POST', `/jobs/${id}/track`, body)
export const detect = (id: string, body: { t?: number | null; start: number; end: number }) =>
  send<{ items: Candidate[] }>('POST', `/jobs/${id}/detect`, body)
export const clipScheduled = (id: string, cid: string, body: { post_id: number; at: string; accounts: string[] }) =>
  send<Job>('POST', `/jobs/${id}/clips/${cid}/scheduled`, body)
export const thumbUrl = (id: string) => `${BASE}/jobs/${id}/thumb.jpg`

/** Import d'un fichier par morceaux (le nginx de cm limite chaque requête à 10 Mo). Une coupure (réseau, redémarrage du
 *  serveur pendant une mise à jour) ne perd rien : on attend que le serveur revienne (jusqu'à ~5 min), on lui demande
 *  combien d'octets il a reçus, et on reprend de là. `onWait` dit à la page que l'import patiente. */
export async function upload(file: File, onProgress: (done: number, total: number) => void, signal?: AbortSignal,
                             onWait?: (waiting: boolean) => void): Promise<string> {
  const { upload_id, chunk } = await send<{ upload_id: string; chunk: number }>('POST', '/uploads', { name: file.name, size: file.size })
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
      if (signal?.aborted || ++fails > 40) throw e
      onWait?.(true)
      await new Promise(r => setTimeout(r, Math.min(15000, 1000 * fails)))
      try { offset = (await call<{ received: number }>(`${BASE}/uploads/${upload_id}`)).received } catch { /* serveur encore absent */ }
    }
  }
  return upload_id
}
