// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker (Proto Cut, API /api/cm/admin/proto-cut pour qui a l'app Clip ; contrat dans docs/PROTO_CUT.md) : types
// de l'API, chemins des fichiers et règles d'affichage sans interface, communs au site et à l'app. Les libellés des
// tables sont en français : le site les affiche tels quels, l'app les passe à sa fonction `t`.

export type Style = 'karaoke' | 'pop' | 'sobre'
export type Layout = 'auto' | 'speaker' | 'center' | 'left' | 'right' | 'blur' | 'fixed' | 'track' | 'compose'
export type Shape = 'rect' | 'round' | 'circle' | 'free'
export type Effect = 'cut' | 'fade' | 'slide' | 'pop'
export interface Box { x: number; y: number; w: number; h: number }
/** Calque d'une mise en page « compose » (api/src/cm/apps/clip/compose.py) : zone `src` de la source posée en `dst` sur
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

/** Droits sur Clip Maker (GET /settings) : `admin` = onglet Réglages, dépenses et limites des invités ; `relay` =
 *  recherche, filtres, tendances et lien d'une vidéo. */
export interface ClipAccess { admin: boolean; relay: boolean }
export type QuotaLimitKey = 'projects_day' | 'active' | 'minutes_day' | 'minutes_video' | 'claude_day' | 'keep'
/** Limites d'un invité et ce qu'il en a pris aujourd'hui (jour de Paris), minutes en minutes ; `resets_at` = minuit
 *  suivant à Paris, ISO avec fuseau. */
export interface ClipQuota {
  limits: Record<QuotaLimitKey, number>
  used: { projects: number; minutes: number; claude: number; active: number }
  left: { projects: number; minutes: number; claude: number; active: number }
  resets_at: string
}
/** Corps `detail` d'un refus de limite (HTTP 429, code « clip_quota ») : `retry_at` null quand la limite se libère à
 *  la fin d'un projet. */
export interface ClipQuotaError { code: 'clip_quota'; message: string; limit: QuotaLimitKey | 'uploads'; retry_at: string | null }
/** Réglages rendus à toute personne qui a Clip : valeurs par défaut du lancement, droits, limites qui restent (`quota`
 *  null pour un admin de CM). */
export interface LaunchSettings {
  clips: number; min_sec: number; max_sec: number; style: Style; layout: Layout; instructions: string
  language: string; whisper_model: string; whisper_models: string[]; max_source_min: number; montage_auto: boolean
  review: boolean; sub_bottom: number; sub_side: number; hook_top: number
  /** Dérush appliqué par défaut à chaque moment trouvé au lancement. */
  derush?: DerushChoice
  access: ClipAccess; quota: ClipQuota | null
}
/** Limites des invités, réglées par un admin (Réglages → « Limites des invités »). */
export type GuestLimitKey = 'guest_projects_day' | 'guest_active' | 'guest_minutes_day' | 'guest_minutes_video' | 'guest_claude_day' | 'guest_keep'
/** Réglages complets, rendus aux seuls admins de CM (`access.admin`). */
export interface Settings extends LaunchSettings, Record<GuestLimitKey, number> {
  model: string; model_suggest: string; model_montage: string; model_review: string; effort: string
  has_key: boolean; key_hint: string | null; has_cookies: boolean; has_proxy: boolean
  pc_url: string; pc_always: boolean; has_pc_token: boolean
  models: string[]
}
/** `disk` et `dir` : admins seulement. */
export interface Status { tools: Record<string, boolean>; ready: boolean; disk?: { free_gb: number; total_gb: number } | null; dir?: string }
export interface SearchItem { id: string; url: string; title: string | null; channel: string | null; duration: number | null; views: number | null; thumbnail: string; license: string | null; published_at?: string | null }
export interface Peak { t: number; value: number }
export interface Source {
  kind: 'url' | 'upload' | 'twitch_clip' | 'twitch_vod'; url?: string; id?: string; extractor?: string; title?: string | null; channel?: string | null
  duration?: number | null; views?: number | null; likes?: number | null; comments?: number | null; upload_date?: string | null
  license?: string | null; language?: string | null; thumbnail?: string | null
  heatmap?: [number, number, number][]; peaks?: Peak[]; chapters?: { start: number; end: number; title: string }[]
  description?: string; tags?: string[]; file_name?: string; account_id?: number; clip_id?: string; video_id?: string; start?: number; end?: number
}
export interface Options {
  review?: boolean
  clips: number; min_sec: number; max_sec: number; style: Style; layout: Layout
  language?: string; whisper_model?: string; model?: string; instructions?: string
  /** « ai » : chaque clip arrive monté par l'IA ; « simple » : clips seulement (montage à la demande). */
  montage?: 'ai' | 'simple'; montage_instructions?: string
  /** Réglages de chaque clip choisis par l'IA ; seulement avec `montage: 'ai'` et une clé Anthropic. */
  auto_settings?: boolean
  /** Programmation automatique des clips relus et bons ; seulement avec `auto_settings`. */
  auto_schedule?: AutoSchedule
  /** Dérush de chaque moment trouvé (défaut : celui des réglages). */
  derush?: DerushChoice
}
export type DerushRhythm = 'none' | 'light' | 'normal' | 'nervous' | 'custom'
/** Choix du lancement et des réglages : un rythme de la table, ou aucun dérush. */
export type DerushChoice = Exclude<DerushRhythm, 'custom'>
/** Réglages du dérush d'un clip (docs/PROTO_CUT.md, « Dérush des clips ») ; `rhythm: 'none'` vient seul. `silence_min` et
 *  `breath` en secondes. */
export interface Derush {
  rhythm: DerushRhythm
  silence_min?: number; breath?: number; fillers?: boolean; false_starts?: boolean; off_topic?: boolean; keep_reactions?: boolean
}
export type CutKind = 'silence' | 'filler' | 'false_start' | 'off_topic'
/** Coupe du dérush, en secondes de la source ; seules les coupes actives d'un clip dont le rythme n'est pas `none` sont
 *  appliquées. Une coupe `off_topic` arrive inactive : c'est une proposition. */
export interface Cut { start: number; end: number; kind: CutKind; reason: string; active: boolean }
/** Réponse de POST /jobs/{id}/derush : `duration` = durée finale ; `ai` dit d'où viennent faux départs et hors sujet ;
 *  `notice` = message à afficher ; `cost` = appel à Claude relevé. */
export interface DerushResult {
  derush: Derush; cuts: Cut[]; duration: number; ai: 'off' | 'cache' | 'claude' | 'local' | 'error'; notice: string | null
  cost: SuggestCost | null
}
export type TikTokPrivacy = 'PUBLIC_TO_EVERYONE' | 'MUTUAL_FOLLOW_FRIENDS' | 'FOLLOWER_OF_CREATOR' | 'SELF_ONLY'
export type AutoPlatform = 'tiktok' | 'youtube' | 'instagram' | 'facebook'
/** Programmation automatique (api/src/cm/apps/clip/autoschedule.py) : `per_day` créneaux (1 à 24) entre `from` et `to`
 *  (« HH:MM », 30 min au moins) dans le fuseau IANA `tz` ; comptes d'un même espace `org_id`. `label` est ajouté par
 *  l'API. `tiktok` est obligatoire avec un compte TikTok. */
export interface AutoSchedule {
  org_id: number | null
  accounts: { platform: AutoPlatform; account_id: number; label?: string }[]
  per_day: number; from: string; to: string; tz: string
  tiktok?: { privacy_level: TikTokPrivacy; allow_comment?: boolean; allow_duet?: boolean; allow_stitch?: boolean; is_aigc?: boolean }
}
/** Décision de l'IA pour un réglage d'un clip, avec sa raison courte. */
export interface AiChoice<T> { value: T; reason: string }
/** Réglages choisis par l'IA ; un réglage illisible est absent. `sub_bottom`, `hook_top` : parts de la hauteur depuis
 *  le haut ; `duration` en secondes. */
export interface AiSettings {
  duration?: AiChoice<number>; style?: AiChoice<Style>; sub_bottom?: AiChoice<number>; hook_top?: AiChoice<number>
  framing?: AiChoice<Layout>; tracking?: AiChoice<boolean>
}
export type ReviewProblemKind = 'face_cut' | 'sub_on_face' | 'sub_on_text' | 'app_zone' | 'empty_band' | 'subject_lost' | 'other'
/** Relecture du clip rendu : `ok` faux = « à revoir » ; `reviews` 1 ou 2 ; `fixed` = une correction a été rendue ;
 *  `pending` pendant la correction ; `error` si la relecture n'a pas pu se faire. */
export interface AiReview {
  ok: boolean; problems: { kind: ReviewProblemKind; detail: string }[]; fixed: boolean; reviews: number
  changes?: Record<string, unknown>; error?: string; pending?: boolean
}
/** Textes de chaque plateforme écrits par l'IA, dans la langue de la vidéo. */
export interface ClipTexts {
  tiktok?: { caption: string; hashtags: string[] }
  youtube?: { title: string; description: string; tags: string[] }
  instagram?: { caption: string }
  facebook?: { description: string }
}
/** Miniature (cover.jpg) : image à `t` s dans le clip, texte court et sa place. */
export interface ClipCover { t: number; text: string; position: 'top' | 'middle' | 'bottom' }
/** Programmation automatique d'un clip ; `at` ISO UTC. */
export interface ClipAutoSchedule { state: 'scheduled' | 'already' | 'review' | 'failed'; reason?: string | null; post_id?: number | null; at?: string | null }
/** Notes d'un moment (0-100) : accroche, rythme, chute, émotion, partage… (api/src/cm/apps/clip/analyze.py). */
export interface ClipScores { hook?: number; flow?: number; payoff?: number; emotion?: number; share?: number; trend?: number; why?: string; estimated?: boolean }
export type PlatformId = 'tiktok' | 'reels' | 'shorts'
/** Indicateurs par réseau (api/src/cm/apps/clip/kpis.py) : adéquation, vues estimées (fourchette), conseils. */
export interface Kpis {
  platforms?: { id: PlatformId; fit: number; why?: string }[]
  views?: Partial<Record<PlatformId, { low: number; mid: number; high: number }>>
  basis?: string; confidence?: string; advice?: string[]
  duration_ok?: Partial<Record<PlatformId, { ok: boolean; ideal: [number, number]; max: number; note: string }>>
  score?: { moment: number; montage: number; combined: number }
}
export interface MontageCheck { ok: boolean; points: number; max: number; note: string }
export type PublicationState = 'none' | 'scheduled' | 'published' | 'failed'
/** Publications d'un clip dans le planning : compteurs en nombre de cibles ; `manual` (à finir à la main) est compris
 *  dans `scheduled` ; `draft` et `removed` n'entrent pas dans `state`. Dates ISO UTC. */
export interface ClipPublication {
  state: PublicationState
  published: number; scheduled: number; failed: number; removed: number; draft: number; manual: number
  next_at: string | null; published_at: string | null; platforms: string[]
}
/** Clips d'un projet par état ; `none` ne compte que les clips créés. */
export interface PublicationCounts { published: number; scheduled: number; failed: number; none: number }
export interface MontageKpi { score: number; details?: Record<string, MontageCheck | { score: number | null; advice: string[] }>; advice?: string[] }
export interface Clip {
  id: string; start: number; end: number; title: string; hook: string; reason: string; score: number | null
  caption: string; hashtags: string[]; status: 'draft' | 'todo' | 'running' | 'done' | 'error'; error?: string | null
  crop_x?: number; target?: { t: number; x: number; y: number; w?: number; h?: number }; sub_bottom?: number; hook_top?: number
  composition?: Composition | null
  scores?: ClipScores; advice?: string[]; kpis?: Kpis; montage_kpi?: MontageKpi; validated_at?: number
  /** Programmé dans le planning de cm (« Programmer les clips », ou automatiquement : `auto`). */
  scheduled?: { post_id: number; at: string; accounts: string[]; auto?: boolean }
  /** État de ses publications dans le planning, calculé par l'API à chaque lecture. */
  publication?: ClipPublication
  style?: Style; layout?: Layout; size?: number; shots?: number | null; manual?: boolean; rendered_at?: number
  ai_settings?: AiSettings; ai_review?: AiReview; texts?: ClipTexts; cover?: ClipCover; auto_schedule?: ClipAutoSchedule
  derush?: Derush; cuts?: Cut[]
  /** Cadrage du dernier rendu réussi, absent sans rendu ou pendant un nouveau rendu. */
  frame_plan?: FramePlan | null
}
/** Réglages de cadrage d'un clip au moment de son rendu, absents à null. */
export interface FrameSettings {
  start: number; end: number; layout: Layout | null; crop_x: number | null; target: NonNullable<Clip['target']> | null
  composition: Composition | null; derush: Derush | null; cuts: Cut[] | null
}
/** Plan de cadrage réellement rendu (docs/PROTO_CUT.md, « Plan de cadrage gardé sur le clip ») : « crop » = recadrage
 *  9:16 en escalier, `shots` [t en s depuis `settings.start`, centre x en part de la largeur] ; « whole » = vidéo
 *  entière sur fond flou ; « compose » = calques, `fixed_size` si rendus à taille fixe. `kept` : passages gardés du
 *  dérush en s de la source, absent sans coupe. `source` en pixels. */
export interface FramePlan {
  source: { w: number; h: number }; kind: 'crop' | 'whole' | 'compose'
  shots?: [number, number][]; fixed_size?: boolean; kept?: [number, number][]
  settings: FrameSettings
}
export type ClipStatus = Clip['status']
/** Champs d'un clip envoyés par le studio (brouillon, validation, finalisation). */
export type DraftClip = Pick<Clip, 'id' | 'start' | 'end' | 'title' | 'hook' | 'caption' | 'hashtags' | 'style' | 'layout'
  | 'crop_x' | 'target' | 'sub_bottom' | 'hook_top' | 'composition' | 'reason' | 'score' | 'derush' | 'cuts'>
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
  publications?: PublicationCounts
}
export interface Segment { s: number; e: number; t: string }
export interface Transcript { language: string; duration: number; model: string; segments: Segment[] }
export interface Template { id: string; label: string }
/** Suivi d'une zone (POST /jobs/{id}/track) : points comme `Layer.track.points`, fenêtre où l'élément est visible. */
export interface TrackResult { points: number[][]; window: [number, number] | null; quality?: number; method?: string }
export interface UploadStart { upload_id: string; chunk: number }
export interface UploadState { received: number; size: number }
/** Dépenses de Claude (api/src/cm/apps/clip/costs.py), en dollars. */
export interface CostSummary {
  usd: number; calls: number
  by_model: Record<string, { usd: number; calls: number; input: number; output: number }>
  by_tool: Record<string, { usd: number; calls: number }>
}
/** Dépenses d'une personne, de la plus chère à la moins chère ; `user_id` null : appels sans personne connue. */
export interface CostUser { user_id: number | null; name: string | null; email: string | null; usd: number; calls: number }
export interface Costs {
  total: CostSummary; tools: Record<string, string>; days: Record<string, number>; jobs: (CostSummary & { id: string; title: string | null })[]
  users: CostUser[]
}
/** Appel à Claude relevé. Un invité ne reçoit que `id` : montant lu par `costUsd`. */
export interface SuggestCost { id: string; usd?: number; model: string }
export interface SearchQuery { q: string; sort: 'views' | 'relevance' | 'date'; cc: boolean; duration: 'any' | 'short' | 'medium' | 'long'; upload: 'any' | 'today' | 'week' | 'month' | 'year' }

/** Ton d'une pastille (statut d'un projet, d'un clip, note). */
export type Tone = 'ok' | 'warn' | 'danger' | 'info' | 'muted'

// --------------------------------------------------------------------------- chemins

export const CLIP_BASE = '/api/cm/admin/proto-cut'
const seg = (s: string) => encodeURIComponent(s)
export const proxyPath = (id: string) => `${CLIP_BASE}/jobs/${seg(id)}/proxy.mp4`
export const thumbPath = (id: string) => `${CLIP_BASE}/jobs/${seg(id)}/thumb.jpg`
/** Calcul des coupes du dérush d'une plage (POST, corps `derushBody` de clip-derush.ts). */
export const derushPath = (id: string) => `${CLIP_BASE}/jobs/${seg(id)}/derush`
/** Fichier d'un clip créé ; `v` (date du rendu) change l'adresse à chaque nouveau rendu, `dl` demande un téléchargement.
 *  `cover.jpg` : miniature de la programmation automatique. */
export function clipFilePath(id: string, cid: string, name: 'clip.mp4' | 'poster.jpg' | 'cover.jpg' | 'hyperframes.zip',
                             v?: number | string | null, dl = false): string {
  const q: string[] = []
  if (v) q.push(`v=${typeof v === 'number' ? Math.round(v) : seg(v)}`)
  if (dl) q.push('dl=1')
  return `${CLIP_BASE}/jobs/${seg(id)}/clips/${seg(cid)}/${name}${q.length ? `?${q.join('&')}` : ''}`
}

/** Import par morceaux : une coupure (réseau, redémarrage du serveur pendant une mise à jour) se rattrape en attendant
 *  le serveur jusqu'à ~5 min (somme des attentes), puis on reprend à l'octet qu'il a reçu. */
export const IMPORT_MAX_FAILS = 40
export const importRetryDelay = (fails: number): number => Math.min(15000, 1000 * fails)

// --------------------------------------------------------------------------- affichage

export const STEPS = [
  ['source', 'Vidéo'], ['download', 'Téléchargement'], ['transcribe', 'Transcription'], ['analyze', 'Meilleurs moments'], ['render', 'Rendu'],
] as const

export const STYLE_LABEL = { karaoke: 'Karaoké', pop: 'Pop', sobre: 'Sobre' } as const
export const LAYOUT_LABEL = { auto: 'Suit le visage', speaker: 'Qui parle', center: 'Centre', left: 'Gauche', right: 'Droite', blur: 'Fond flou', fixed: 'Cadre fixe', track: 'Suit une cible', compose: 'Calques' } as const
/** Cadrages proposés au lancement d'un projet. */
export const LAUNCH_LAYOUTS: Layout[] = ['auto', 'speaker', 'center', 'blur']
export const DURATIONS: [string, number, number][] = [['15–30 s', 15, 30], ['20–60 s', 20, 60], ['30–90 s', 30, 90]]

/** 75 → « 1:15 », 3725 → « 1:02:05 ». */
export function fmtTime(sec: number | null | undefined, tenths = false): string {
  if (sec == null || !isFinite(sec)) return '–'
  const s = Math.max(0, sec)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  const rest = s % 60
  const ss = tenths ? rest.toFixed(1).padStart(4, '0') : String(Math.floor(rest)).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

/** 1234567 → « 1,2 M », 15300 → « 15 k ». */
export function fmtCount(n: number | null | undefined): string {
  if (n == null) return '–'
  if (n >= 1e9) return `${(n / 1e9).toFixed(1).replace('.', ',').replace(',0', '')} Md`
  if (n >= 1e6) return `${(n / 1e6).toFixed(1).replace('.', ',').replace(',0', '')} M`
  if (n >= 1e4) return `${Math.round(n / 1e3)} k`
  if (n >= 1e3) return `${(n / 1e3).toFixed(1).replace('.', ',').replace(',0', '')} k`
  return String(n)
}

export function fmtSize(bytes: number | null | undefined): string {
  if (!bytes) return ''
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1).replace('.', ',')} Go` : `${Math.max(1, Math.round(bytes / 1e6))} Mo`
}

/** Licence lisible : « Creative Commons BY » pour une URL creativecommons.org, sinon le texte donné. */
export function licenseLabel(lic: string | null | undefined): string | null {
  if (!lic) return null
  const m = lic.match(/creativecommons\.org\/licenses\/([a-z-]+)/i)
  if (m) return `Creative Commons ${m[1].toUpperCase()}`
  if (/creative commons/i.test(lic)) return 'Creative Commons'
  return lic
}
export const isFreeLicense = (lic: string | null | undefined) => !!lic && /creative ?commons|domaine public|public domain|cc0/i.test(lic)

/** Courbe d'audience en chemin SVG (aire), dans une boîte w×h ; heatmap = [[début, fin, valeur 0-1], …]. */
export function heatmapPath(heatmap: [number, number, number][], duration: number, w: number, h: number): string {
  if (!heatmap.length || !duration) return ''
  const x = (t: number) => +(t / duration * w).toFixed(1)
  const y = (v: number) => +(h - v * (h - 2)).toFixed(1)
  const pts = heatmap.map(([s, e, v]) => `L${x((s + e) / 2)},${y(v)}`)
  return `M0,${h} L0,${y(heatmap[0][2])} ${pts.join(' ')} L${w},${y(heatmap.at(-1)?.[2] ?? 0)} L${w},${h} Z`
}

/** Score d'un clip en ton de pastille. */
export function scoreTone(score: number | null | undefined): 'ok' | 'warn' | 'muted' {
  if (score == null) return 'muted'
  return score >= 75 ? 'ok' : score >= 50 ? 'warn' : 'muted'
}

/** Préréglage de durée qui correspond à min/max, sinon -1. */
export const durationIndex = (min: number, max: number) => DURATIONS.findIndex(([, a, b]) => a === min && b === max)

/** Un projet travaille encore (rafraîchir la page). */
export const busy = (status: string) => status === 'queued' || status === 'running'

/** Lien YouTube ou autre adresse de vidéo collée dans le champ de recherche. */
export const looksLikeUrl = (s: string) => /^https?:\/\/\S+\.\S+/i.test(s.trim())
/** Texte du lien vers la vidéo d'origine : « Voir sur YouTube » pour un lien YouTube, sinon « Voir l'originale ». */
export const originLabel = (url?: string | null) => /^https?:\/\/([\w-]+\.)*(youtube\.com|youtu\.be)\//i.test(url || '') ? 'Voir sur YouTube' : "Voir l'originale"

/** Texte prêt à coller pour publier : légende + hashtags. */
export const postText = (caption: string, hashtags: string[]) => [caption.trim(), hashtags.join(' ')].filter(Boolean).join('\n\n')

/** Nombre de clips « Auto » (même règle que api/src/cm/apps/clip/analyze.py `auto_count`) : 2 min → 3, 10 min → 6,
 *  30 min → 11, 1 h et plus → 15, sans dépasser ce que la vidéo peut contenir. */
export function autoClips(duration: number | null | undefined, minSec: number): number {
  const d = duration || 0
  const n = Math.round(2 * Math.sqrt(Math.max(d, 1) / 60))
  const fit = Math.floor(d / Math.max(minSec * 1.5, 1)) || 1
  return Math.max(1, Math.min(n, fit, 15))
}

/** Thèmes de l'onglet « Nouveau » : un clic = les vidéos les plus vues du moment sur ce thème (recherche YouTube
 *  triée par vues), sauf « Tendances » (classement des vidéos populaires de YouTube, par pays). La recherche depuis le
 *  serveur ne suit pas le pays : la langue passe par les mots de la requête (`fr` / `world`). */
export type Lang = 'fr' | 'world'
export const THEMES: { id: string; label: string; fr?: string; world?: string }[] = [
  { id: 'trend', label: '🔥 Tendances' },
  { id: 'podcast', label: '🎙️ Podcasts', fr: 'podcast français', world: 'podcast' },
  { id: 'interview', label: '🎤 Interviews', fr: 'interview français', world: 'interview' },
  { id: 'business', label: '💼 Business', fr: 'entrepreneur business français', world: 'entrepreneur business' },
  { id: 'ia', label: '🤖 IA et tech', fr: 'intelligence artificielle', world: 'artificial intelligence' },
  { id: 'argent', label: '💸 Argent', fr: 'argent investissement', world: 'money investing' },
  { id: 'motivation', label: '⚡ Motivation', fr: 'motivation développement personnel', world: 'motivation self improvement' },
  { id: 'humour', label: '😂 Humour', fr: 'humour français stand up', world: 'stand up comedy' },
  { id: 'science', label: '🔬 Science', fr: 'science vulgarisation', world: 'science explained' },
  { id: 'histoire', label: '🏛️ Histoire', fr: 'histoire documentaire', world: 'history documentary' },
  { id: 'debat', label: '🗣️ Débats', fr: 'débat français', world: 'debate' },
  { id: 'sport', label: '⚽ Sport', fr: 'sport français', world: 'sports' },
  { id: 'gaming', label: '🎮 Gaming', fr: 'gaming français', world: 'gaming' },
  { id: 'cuisine', label: '🍳 Cuisine', fr: 'recette cuisine', world: 'cooking recipe' },
  { id: 'sante', label: '🧠 Santé', fr: 'santé nutrition', world: 'health nutrition' },
  { id: 'voyage', label: '✈️ Voyage', fr: 'voyage vlog français', world: 'travel vlog' },
]
export const themeQuery = (id: string, lang: Lang) => { const t = THEMES.find(x => x.id === id); return t ? (t[lang] || null) : null }

/** « il y a 3 h », « il y a 2 j » (date ISO), vide sans date. */
export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return ''
  const h = Math.max(0, (now - new Date(iso).getTime()) / 3.6e6)
  return h < 1 ? 'il y a moins d’1 h' : h < 48 ? `il y a ${Math.round(h)} h` : `il y a ${Math.round(h / 24)} j`
}

/** Montant d'un coût relevé, null quand l'API ne le donne pas (invité). */
export const costUsd = (c: { usd?: number } | null | undefined): number | null => typeof c?.usd === 'number' ? c.usd : null

/** Prix en dollars lisible : « 0,24 $ », « 0,003 $ », « < 0,001 $ ». */
export function fmtUsd(v: number | null | undefined): string {
  if (v == null) return '–'
  if (v === 0) return '0 $'
  if (v < 0.001) return '< 0,001 $'
  const digits = v >= 1 ? 2 : v >= 0.01 ? 3 : 4
  return `${v.toFixed(digits).replace(/0+$/, '').replace(/\.$/, '').replace('.', ',')} $`
}

export const MODEL_LABEL: Record<string, string> = { 'claude-opus-5-5': 'Opus 5.5', 'claude-sonnet-5-5': 'Sonnet 5.5', 'claude-haiku-5-5': 'Haiku 5.5' }
/** Prix publics ($ par million de jetons, entrée / sortie), même table que api/src/cm/apps/clip/costs.py. */
export const MODEL_PRICE: Record<string, [number, number]> = { 'claude-opus-5-5': [4, 20], 'claude-sonnet-5-5': [2, 10], 'claude-haiku-5-5': [0.1, 0.5] }
export const modelOption = (m: string) => `${MODEL_LABEL[m] || m}${MODEL_PRICE[m] ? ` · ${MODEL_PRICE[m][0]} $ / ${MODEL_PRICE[m][1]} $ par M de jetons` : ''}`

/** Zones recouvertes par l'interface de chaque appli sur une vidéo 9:16 (parts de la largeur / hauteur ; approximations :
 *  en-tête, boutons à droite, légende et pseudo en bas). Les applis les changent de temps en temps. */
export type Platform9x16 = 'tiktok' | 'reels' | 'shorts'
export const SAFE_ZONES: Record<Platform9x16, { label: string; zones: { x: number; y: number; w: number; h: number }[] }> = {
  tiktok: { label: 'TikTok', zones: [{ x: 0, y: 0, w: 1, h: 0.09 }, { x: 0.86, y: 0.36, w: 0.14, h: 0.5 }, { x: 0, y: 0.8, w: 1, h: 0.2 }] },
  reels: { label: 'Reels', zones: [{ x: 0, y: 0, w: 1, h: 0.08 }, { x: 0.86, y: 0.48, w: 0.14, h: 0.4 }, { x: 0, y: 0.82, w: 1, h: 0.18 }] },
  shorts: { label: 'Shorts', zones: [{ x: 0, y: 0, w: 1, h: 0.08 }, { x: 0.87, y: 0.42, w: 0.13, h: 0.45 }, { x: 0, y: 0.83, w: 1, h: 0.17 }] },
}

/** La zone des sous-titres (bas à `bottom`, ~12 % de haut, marges `side`) touche-t-elle une zone de l'appli ? */
export function captionHits(bottom: number, side: number, p: Platform9x16): boolean {
  const cap = { x: side, y: bottom - 0.12, w: 1 - 2 * side, h: 0.12 }
  return SAFE_ZONES[p].zones.some(z => cap.x < z.x + z.w && cap.x + cap.w > z.x && cap.y < z.y + z.h && cap.y + cap.h > z.y)
}

export type Word = [string, number, number]
/** Instant calé sur un mot : le début du mot le plus proche (début d'un moment) ou sa fin (fin d'un moment). */
export function snapTime(t: number, words: Word[], edge: 'start' | 'end', within = 1.5): number {
  let best = t, dist = within
  for (const [, s, e] of words) {
    const v = edge === 'start' ? s : e
    const d = Math.abs(v - t)
    if (d < dist) { dist = d; best = v }
  }
  return Math.round(best * 100) / 100
}

/** Mots affichés à l'instant `t` dans l'aperçu : le groupe de `n` mots qui contient le mot prononcé. */
export function captionAt(words: Word[], t: number, n = 3): { text: string[]; active: number } | null {
  const i = words.findIndex(([, s, e]) => t >= s - 0.05 && t < e + 0.15)
  if (i < 0) return null
  const g = Math.floor(i / n) * n
  return { text: words.slice(g, g + n).map(w => w[0]), active: i - g }
}

/** Largeur d'un cadre 9:16 dans une image de rapport `ratio` (largeur / hauteur), en part de la largeur. */
export const cropFrac = (ratio: number) => Math.min(1, (9 / 16) / ratio)

// --------------------------------------------------------------------------- programmation d'une série de clips

/** Jour local « AAAA-MM-JJ ». */
export const dayKey = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const atMinutes = (day: Date, m: number) => { const d = new Date(day); d.setHours(0, 0, 0, 0); d.setMinutes(m); return d }

/** Heures d'une journée (minutes depuis minuit) : `perDay` créneaux répartis dans [from, to], chacun au milieu de sa
 *  part, arrondi à 5 min et décalé de 7 min s'il tombe pile sur l'heure (heures pile : tout le monde publie). */
export function daySlots(from: number, to: number, perDay: number): number[] {
  const span = Math.max(to - from, 5)
  const out: number[] = []
  for (let i = 0; i < perDay; i++) {
    let m = Math.round((from + span * (i + 0.5) / perDay) / 5) * 5
    if (m % 60 === 0) m += 7
    out.push(Math.min(Math.max(m, from), to))
  }
  return out
}

export interface SeriesOptions {
  /** Premier jour possible (heure ignorée). */
  start: Date
  /** Plage horaire, en minutes depuis minuit (ex. 7 h = 420). */
  from: number; to: number
  perDay: number
  /** « after » : à la suite de ce qui est déjà prévu ; « fill » : compléter chaque jour jusqu'à perDay. */
  mode: 'after' | 'fill'
  /** Publications déjà prévues, par compte choisi (heures). */
  existing: Date[][]
  /** Pas avant (ex. maintenant + 20 min). */
  notBefore?: Date
}

/** Heures de publication de `n` clips. Un jour compte comme le compte le plus chargé ce jour-là ; en mode « fill », un
 *  créneau trop proche d'une publication déjà prévue (moins de la moitié de l'écart entre créneaux) est sauté. */
export function planSeries(n: number, o: SeriesOptions): Date[] {
  const per = Math.max(1, Math.min(o.perDay, 24))
  const slots = daySlots(o.from, o.to, per)
  const gap = Math.max(10, (o.to - o.from) / per / 2) * 60000
  const all = o.existing.flat()
  const byDay = (d: Date) => Math.max(0, ...o.existing.map(list => list.filter(x => dayKey(x) === dayKey(d)).length))
  let day = new Date(o.start); day.setHours(0, 0, 0, 0)
  if (o.mode === 'after' && all.length) {
    const last = new Date(Math.max(...all.map(d => d.getTime())))
    if (last >= day) { day = new Date(last); day.setHours(0, 0, 0, 0); day.setDate(day.getDate() + 1) }
  }
  const out: Date[] = []
  for (let guard = 0; out.length < n && guard < 400; guard++) {
    const free = o.mode === 'fill' ? Math.max(0, per - byDay(day)) : per
    let used = 0
    for (const m of slots) {
      if (out.length >= n || used >= free) break
      const at = atMinutes(day, m)
      if (o.notBefore && at < o.notBefore) continue
      if (o.mode === 'fill' && all.some(x => Math.abs(x.getTime() - at.getTime()) < gap)) continue
      out.push(at); used++
    }
    day.setDate(day.getDate() + 1)
  }
  return out
}

/** Ce qui est déjà prévu à partir de `from` : total, dernier jour, et jusqu'à quel jour on a au moins `perDay`
 *  publications chaque jour (sur le compte le plus chargé). */
export function coverage(existing: Date[][], perDay: number, from: Date): { total: number; last: Date | null; fullUntil: Date | null } {
  const start = new Date(from); start.setHours(0, 0, 0, 0)
  const future = existing.map(l => l.filter(d => d >= start))
  const all = future.flat()
  const last = all.length ? new Date(Math.max(...all.map(d => d.getTime()))) : null
  let fullUntil: Date | null = null
  const day = new Date(start)
  for (let i = 0; i < 400; i++) {
    const c = Math.max(0, ...future.map(l => l.filter(x => dayKey(x) === dayKey(day)).length))
    if (c < perDay) break
    fullUntil = new Date(day); day.setDate(day.getDate() + 1)
  }
  return { total: Math.max(0, ...future.map(l => l.length)), last, fullUntil }
}
