// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-jobs.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : règles des écrans de projets, communes au site et à l'app (recherche de vidéos, page d'un projet, clip
// à la main, programmation d'une série, coûts et réglages). Sans interface ; libellés en français comme dans clip.ts.
import { LAYOUT_LABEL, STYLE_LABEL, THEMES, busy, themeQuery, MODEL_LABEL } from './clip.ts'
import type {
  AiReview, AiSettings, AutoPlatform, AutoSchedule, Clip, ClipAutoSchedule, ClipPublication, ClipTexts, CostSummary, Job, JobStatus,
  JobSummary, Lang, LaunchSettings, Options, PublicationCounts, PublicationState, ReviewProblemKind, SearchQuery, Segment, Source, TikTokPrivacy, Tone,
} from './clip.ts'
import { isPlatform, platformDef } from '../../../socle/platforms.ts'

// --------------------------------------------------------------------------- recherche

export type Region = 'FR' | 'US' | 'GB'
export const REGION_LABEL: Record<Region, string> = { FR: 'France', US: 'États-Unis', GB: 'Royaume-Uni' }
export type Filters = Omit<SearchQuery, 'q'> & { lang: Lang; region: Region }
export const DEFAULT_FILTERS: Readonly<Filters> = { sort: 'views', cc: true, duration: 'any', upload: 'any', lang: 'fr', region: 'FR' }

const ALLOWED: { [K in keyof Filters]: readonly Filters[K][] } = {
  sort: ['views', 'relevance', 'date'], cc: [true, false], duration: ['any', 'short', 'medium', 'long'],
  upload: ['any', 'today', 'week', 'month', 'year'], lang: ['fr', 'world'], region: ['FR', 'US', 'GB'],
}

const parseJson = (raw: string | null): unknown => {
  try { return raw ? JSON.parse(raw) : null } catch { return null }
}

/** Filtres gardés sur l'appareil : chaque valeur illisible prend sa valeur par défaut. */
export function parseFilters(raw: string | null): Filters {
  const r = parseJson(raw)
  const o = (r && typeof r === 'object' ? r : {}) as Record<string, unknown>
  const out = { ...DEFAULT_FILTERS } as Record<string, unknown>
  for (const k of Object.keys(ALLOWED) as (keyof Filters)[]) {
    if ((ALLOWED[k] as readonly unknown[]).includes(o[k])) out[k] = o[k]
  }
  return out as Filters
}

/** Dernière liste ouverte de l'onglet « Nouveau » : un thème ou une recherche. Le site a aussi gardé la forme
 *  `{kind: 'theme', id}` / `{kind: 'search', q}`, relue pareil. */
export type Current = { theme: string } | { q: string }
export function parseCurrent(raw: string | null): Current {
  const r = parseJson(raw) as Record<string, unknown> | null
  if (r && typeof r === 'object') {
    const theme = r.kind === 'theme' ? r.id : r.theme
    if (typeof theme === 'string' && THEMES.some(t => t.id === theme)) return { theme }
    if ((r.kind === undefined || r.kind === 'search') && typeof r.q === 'string' && r.q.trim()) return { q: r.q.trim() }
  }
  return { theme: 'trend' }
}

export type SearchPlan =
  | { kind: 'search'; query: SearchQuery }
  | { kind: 'trending'; region: Region; category: '0'; longOnly: boolean }

/** Requête de la liste en cours : recherche libre, thème (les plus vues, « cette semaine » si aucune date n'est
 *  choisie), ou tendances du pays. */
export function searchPlan(current: Current, f: Filters): SearchPlan {
  const base = { sort: f.sort, cc: f.cc, duration: f.duration, upload: f.upload }
  if ('q' in current) return { kind: 'search', query: { q: current.q, ...base } }
  const tq = themeQuery(current.theme, f.lang)
  if (tq) return { kind: 'search', query: { q: tq, ...base, sort: 'views', upload: f.upload === 'any' ? 'week' : f.upload } }
  return { kind: 'trending', region: f.region, category: '0', longOnly: f.duration !== 'short' }
}

/** Identifiant d'une vidéo YouTube dans un lien (watch, youtu.be, shorts), pour relier un résultat à son projet. */
export const videoKey = (url?: string | null, id?: string | null): string =>
  id || (url || '').match(/(?:v=|youtu\.be\/|shorts\/)([\w-]{6,})/)?.[1] || url || ''

// --------------------------------------------------------------------------- projet

export const optionsOf = (s: LaunchSettings & { model?: string }): Options => ({
  montage: s.montage_auto ? 'ai' : 'simple', review: s.review, clips: s.clips, min_sec: s.min_sec, max_sec: s.max_sec,
  style: s.style, layout: s.layout, instructions: s.instructions, model: s.model, ...(s.derush ? { derush: s.derush } : {}),
})

/** Vidéo plus longue que la limite des réglages. */
export const tooLong = (source: Source | null | undefined, settings: Pick<LaunchSettings, 'max_source_min'> | null | undefined): boolean =>
  !!(settings && source?.duration && source.duration > settings.max_source_min * 60)

export const STATUS_PILL: Record<JobStatus, { label: string; tone: Tone }> = {
  queued: { label: 'En attente', tone: 'muted' }, running: { label: 'En cours', tone: 'info' }, done: { label: 'Terminé', tone: 'ok' },
  error: { label: 'Erreur', tone: 'danger' }, interrupted: { label: 'Reprise…', tone: 'warn' }, review: { label: 'À valider', tone: 'info' },
}
export const TOOL_LABEL: Record<string, string> = { ffmpeg: 'ffmpeg', yt_dlp: 'yt-dlp', deno: 'Deno (YouTube)', whisper: 'Whisper', opencv: 'OpenCV (visages)', anthropic: 'SDK Anthropic' }
export const WHISPER_LABEL: Record<string, string> = { base: 'base (rapide)', small: 'small', medium: 'medium (lent)', 'large-v3-turbo': 'large-v3-turbo (très lent)' }

/** Nouvelle sélection ou clip à la main : il faut la transcription, et que le projet ne travaille plus. */
export const canEdit = (job: Job): boolean => !busy(job.status) && job.steps.transcribe.status === 'done'
/** Studio : revue clip par clip (à valider), et lecture des clips créés (terminé). */
export const isStudio = (job: Job): boolean => job.status === 'review' || (job.status === 'done' && job.clips.length > 0)
export const jobPollActive = (job: Job | null | undefined): boolean =>
  !!job && (busy(job.status) || !!job.render_active || job.clips.some(c => c.status === 'running' || c.status === 'todo'))
export const listPollActive = (items: JobSummary[] | null | undefined): boolean => !!items?.some(j => busy(j.status))

// --------------------------------------------------------------------------- clip à la main, retouche

export const CLIP_MIN_SEC = 3
export const CLIP_MAX_SEC = 180

/** Phrases choisies dans la transcription : le 1er toucher fixe le début, le 2e la fin (dans l'ordre), un 3e recommence. */
export function rangePick(a: number | null, b: number | null, i: number): [number | null, number | null] {
  if (a == null || b != null) return [i, null]
  return i < a ? [i, a] : [a, i]
}

/** Début, fin et durée des phrases `lo` à `hi` (une seule phrase si `hi` manque). */
export function segmentSpan(segments: Segment[], lo: number | null, hi: number | null): { start: number; end: number; len: number } | null {
  if (lo == null || !segments[lo]) return null
  const last = segments[hi ?? lo]
  if (!last) return null
  const start = segments[lo].s, end = last.e
  return { start, end, len: end - start }
}

/** Clip à créer, avec une marge pour ne pas couper le premier ni le dernier mot ; null hors 3 s - 3 min. */
export function manualClip(segments: Segment[], lo: number | null, hi: number | null, title: string): { start: number; end: number; title?: string } | null {
  const span = segmentSpan(segments, lo, hi)
  if (!span || span.len < CLIP_MIN_SEC || span.len > CLIP_MAX_SEC) return null
  return { start: Math.max(0, span.start - 0.08), end: span.end + 0.15, title: title.trim() || undefined }
}

/** Phrase déjà couverte par un clip (marquée dans la transcription). */
export const segInClip = (seg: Segment, clips: Pick<Clip, 'start' | 'end'>[]): boolean =>
  clips.some(c => seg.s >= c.start - 0.2 && seg.e <= c.end + 0.3)

/** Fin maximale d'une retouche : la durée de la vidéo, sinon une minute après le clip. */
export const editLimit = (job: Job, clip: Pick<Clip, 'end'>): number => job.source.duration || job.media?.duration || clip.end + 60

/** Borne retouchée au bouton : 3 s au moins entre début et fin, dans la vidéo, au dixième. */
export function stepperClamp(kind: 'start' | 'end', value: number, clip: Pick<Clip, 'start' | 'end'>, duration: number): number {
  const [min, max] = kind === 'start' ? [0, clip.end - CLIP_MIN_SEC] : [clip.start + CLIP_MIN_SEC, duration]
  return Math.round(Math.min(max, Math.max(min, value)) * 10) / 10
}

// --------------------------------------------------------------------------- programmation d'une série

export interface SeriesPrefs { from: string; to: string; perDay: number; order: 'score' | 'video'; mode: 'after' | 'fill'; picked: string[] }
export const DEFAULT_SERIES_PREFS: Readonly<SeriesPrefs> = { from: '07:00', to: '21:00', perDay: 5, order: 'score', mode: 'after', picked: [] }

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/

/** Préférences gardées sur l'appareil : chaque valeur illisible prend sa valeur par défaut. « chrono », valeur
 *  gardée par le site, vaut « video ». */
export function parseSeriesPrefs(raw: string | null): SeriesPrefs {
  const r = parseJson(raw)
  const o = (r && typeof r === 'object' ? r : {}) as Record<string, unknown>
  const d = DEFAULT_SERIES_PREFS
  const perDay = typeof o.perDay === 'number' && Number.isInteger(o.perDay) && o.perDay >= 1 && o.perDay <= 24 ? o.perDay : d.perDay
  return {
    from: typeof o.from === 'string' && HHMM.test(o.from) ? o.from : d.from,
    to: typeof o.to === 'string' && HHMM.test(o.to) ? o.to : d.to,
    perDay,
    order: o.order === 'score' || o.order === 'video' ? o.order : o.order === 'chrono' ? 'video' : d.order,
    mode: o.mode === 'after' || o.mode === 'fill' ? o.mode : d.mode,
    picked: Array.isArray(o.picked) ? o.picked.filter((x): x is string => typeof x === 'string') : [],
  }
}

/** « 07:30 » → 450 minutes depuis minuit. */
export const toMin = (v: string): number => { const [h, m] = v.split(':').map(Number); return (h || 0) * 60 + (m || 0) }
const pad = (n: number) => String(n).padStart(2, '0')
/** Date locale au format d'un champ `datetime-local` (« AAAA-MM-JJTHH:MM »). */
export const localInput = (d: Date): string =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`

/** Nom de fichier d'un clip (sans extension) tiré de son titre. */
export function clipFileName(title: string | null | undefined): string {
  return (title || '').replaceAll(/[^\p{L}\p{N}]+/gu, '-').toLowerCase().slice(0, 60).replaceAll(/^-+|-+$/g, '') || 'clip'
}

/** Meilleures notes d'abord, ou ordre de la vidéo. */
export function orderClips<T extends Pick<Clip, 'score' | 'start'>>(clips: readonly T[], order: SeriesPrefs['order']): T[] {
  return [...clips].sort((a, b) => order === 'score' ? (b.score ?? -1) - (a.score ?? -1) : a.start - b.start)
}

/** Délai minimal avant la première publication d'une série. */
export const SERIES_LEAD_MIN = 20
export const notBefore = (now: Date): Date => new Date(now.getTime() + SERIES_LEAD_MIN * 60000)
export const SERIES_MIN_RANGE_MIN = 30

export const SERIES_PROBLEM = {
  noAccount: 'Choisissez au moins un compte.',
  noClip: 'Aucun clip à programmer.',
  range: 'La plage horaire doit durer au moins 30 minutes.',
  spaces: 'Ces comptes sont dans des espaces différents : choisissez des comptes d’un même espace.',
  noSlot: 'Un clip n’a pas de créneau : élargissez la plage horaire ou ajoutez des vidéos par jour.',
  tooSoon: 'Une heure de publication est trop proche : 20 minutes au moins après maintenant.',
} as const

/** Ce qui empêche d'envoyer la série (hors réglages des réseaux) ; `from`/`to` en minutes depuis minuit. Une
 *  publication appartient à un seul espace : tous les comptes choisis doivent être du même. Avec `now`, une heure à
 *  moins de SERIES_LEAD_MIN minutes est refusée : à ne passer que par un écran qui recalcule son plan avec l'heure. */
export function seriesProblems(o: {
  chosenOrgs: readonly (number | string | null | undefined)[]
  rows: readonly { at: Date | null | undefined }[]
  from: number; to: number; now?: Date
}): string[] {
  const out: string[] = []
  if (!o.chosenOrgs.length) out.push(SERIES_PROBLEM.noAccount)
  if (!o.rows.length) out.push(SERIES_PROBLEM.noClip)
  if (o.to - o.from < SERIES_MIN_RANGE_MIN) out.push(SERIES_PROBLEM.range)
  if (new Set(o.chosenOrgs.map(x => x ?? null)).size > 1) out.push(SERIES_PROBLEM.spaces)
  if (o.rows.some(r => !r.at)) out.push(SERIES_PROBLEM.noSlot)
  if (o.now) {
    const first = notBefore(o.now)
    if (o.rows.some(r => r.at && r.at < first)) out.push(SERIES_PROBLEM.tooSoon)
  }
  return out
}

/** Référence d'une publication de clip : une seconde programmation du même clip est refusée (409 duplicate_ref). */
export const postRef = (jobId: string, clipId: string): string => `proto-cut/${jobId}/${clipId}`

// --------------------------------------------------------------------------- état de publication

/** Texte à `{variables}` : le site remplace les variables, l'app le passe à `t` avec `vars` (et la date formatée). */
export interface Phrase { text: string; vars: Record<string, string | number>; tone: Tone }

export const PUBLICATION_PILL: Record<PublicationState, { label: string; tone: Tone }> = {
  published: { label: 'Publié', tone: 'ok' }, scheduled: { label: 'Planifié', tone: 'info' },
  failed: { label: 'En échec', tone: 'danger' }, none: { label: 'Non programmé', tone: 'muted' },
}
/** Marque de l'état sur la puce d'un clip dans le studio. */
export const PUBLICATION_MARK: Record<PublicationState, string> = { published: '✓', scheduled: '📅', failed: '⚠', none: '' }

/** Un état de publication se montre quel que soit le statut du clip ; « Non programmé » seulement sur un clip créé. */
export const publicationShown = (c: Pick<Clip, 'status' | 'publication'>): boolean =>
  !!c.publication && (c.publication.state !== 'none' || c.status === 'done')

/** En ligne sur une partie des plateformes seulement, le reste en attente ou en échec. */
export const isPartial = (p: ClipPublication): boolean => p.state === 'published' && p.scheduled + p.failed > 0

export function publicationPill(p: ClipPublication): Phrase {
  if (isPartial(p)) return { text: 'Publié {n}/{total}', vars: { n: p.published, total: p.published + p.scheduled + p.failed }, tone: 'ok' }
  const pill = PUBLICATION_PILL[p.state]
  return { text: pill.label, vars: {}, tone: pill.tone }
}

const PARTS: { key: keyof PublicationCounts; one: string; many: string; tone: Tone }[] = [
  { key: 'published', one: '{n} publié', many: '{n} publiés', tone: 'ok' },
  { key: 'scheduled', one: '{n} planifié', many: '{n} planifiés', tone: 'info' },
  { key: 'failed', one: '{n} en échec', many: '{n} en échec', tone: 'danger' },
  { key: 'none', one: '{n} non programmé', many: '{n} non programmés', tone: 'muted' },
]

/** Résumé d'un projet dans la liste ; rien tant qu'aucun clip n'est passé par le planning. */
export function publicationParts(c: PublicationCounts | null | undefined): Phrase[] {
  if (!c || c.published + c.scheduled + c.failed === 0) return []
  return PARTS.filter(x => c[x.key] > 0)
    .map(x => ({ text: c[x.key] === 1 ? x.one : x.many, vars: { n: c[x.key] }, tone: x.tone }))
}

/** Ligne sous un clip ; `at` est la date à formater en `{date}`. */
export function publicationLine(p: ClipPublication | null | undefined): (Phrase & { at: string | null }) | null {
  if (!p || p.state === 'none') return null
  if (p.state === 'scheduled') {
    if (p.manual === p.scheduled) return { text: 'À terminer à la main dans le planning', vars: {}, tone: 'info', at: null }
    if (!p.platforms.length) return { text: 'Programmé le {date}', vars: {}, tone: 'info', at: p.next_at }
    const platforms = p.platforms.map(x => isPlatform(x) ? platformDef(x).label : x).join(', ')
    return { text: 'Programmé le {date} · {platforms}', vars: { platforms }, tone: 'info', at: p.next_at }
  }
  if (p.state === 'published') return { text: 'Publié le {date}', vars: {}, tone: 'ok', at: p.published_at }
  return { text: 'Échec de la publication : à revoir dans le planning', vars: {}, tone: 'danger', at: null }
}

/** Pourquoi un clip est déjà pris dans le planning (programmation d'une série) ; `at` est la date à formater en `{day}`. */
export function scheduleHint(p: ClipPublication | null | undefined): { text: string; at: string | null } | null {
  if (!p) return null
  if (p.state === 'scheduled') {
    return p.next_at ? { text: 'déjà programmé le {day}', at: p.next_at } : { text: 'à terminer à la main dans le planning', at: null }
  }
  if (p.state === 'published') return { text: 'déjà publié', at: null }
  if (p.state === 'failed') return { text: 'en échec dans le planning', at: null }
  if (p.draft > 0) return { text: 'en brouillon dans le planning', at: null }
  if (p.removed > 0) return { text: 'retiré du planning', at: null }
  return null
}

// --------------------------------------------------------------------------- coûts et réglages

const TOOL_COST_LABEL: Record<string, string> = {
  selection: 'Sélection des moments', idees: 'Idées de consignes', montage: 'Montage par calques', reglages: 'Réglages choisis par l’IA',
  relecture: 'Relecture des clips', textes: 'Textes par plateforme', miniature: 'Miniature', derush: 'Dérush',
}

export interface CostRow {
  kind: 'model' | 'tool'; key: string; label: string; usd: number; calls: number
  /** Jetons lus et écrits (lignes par modèle). */
  input?: number; output?: number
}

/** Détail d'un coût : une ligne par modèle, puis une par outil (libellés de l'API d'abord). */
export function costRows(costs: CostSummary, tools?: Record<string, string>): CostRow[] {
  const toolLabel: Record<string, string> = { ...TOOL_COST_LABEL, ...(tools || {}) }
  return [
    ...Object.entries(costs.by_model).map(([m, v]): CostRow => ({
      kind: 'model', key: m, label: MODEL_LABEL[m] || m, usd: v.usd, calls: v.calls, input: v.input, output: v.output,
    })),
    ...Object.entries(costs.by_tool).map(([k, v]): CostRow => ({ kind: 'tool', key: k, label: toolLabel[k] || k, usd: v.usd, calls: v.calls })),
  ]
}

/** Cookies d'un fichier cookies.txt : lignes non vides et non commentées. « #HttpOnly_ » marque un cookie (format
 *  Netscape), pas un commentaire. */
export const cookieLines = (text: string): string[] =>
  text.split(/\r?\n/).filter(l => l.trim() && (!l.startsWith('#') || l.startsWith('#HttpOnly_')))

// --------------------------------------------------------------------------- IA de A à Z

/** Message du lancement sans clé : « Clips + montage » et la programmation automatique ont besoin de Claude. */
export const NO_KEY = 'Ajoutez une clé Anthropic dans les réglages.'
/** Champs remplacés par « Choisi par l'IA » en « Clips + montage ». */
export const AI_PICKED_FIELDS = ['Nombre de clips', 'Durée de chaque clip', 'Sous-titres', 'Cadrage 9:16'] as const
export const AI_PICKED = 'Choisi par l’IA'

/** Mode affiché et envoyé : « Clips + montage » seulement avec une clé Anthropic. */
export const launchMode = (o: Pick<Options, 'montage'>, hasKey: boolean): 'ai' | 'simple' =>
  hasKey && (o.montage || 'ai') === 'ai' ? 'ai' : 'simple'

/** Options envoyées au lancement (nouveau projet, nouvelle sélection). « Clips + montage » = réglages choisis par l'IA,
 *  avec la case de programmation (absente = décochée). « Clips seulement » : options inchangées ; `auto_settings: false`
 *  seulement si elles venaient d'un projet en « Clips + montage », sinon l'API garderait ses réglages choisis par l'IA. */
export function launchOptions(o: Options, ctx: { hasKey: boolean; auto: AutoSchedule | null }): Options {
  const base: Options = { ...o }
  delete base.auto_settings
  delete base.auto_schedule
  if (launchMode(o, ctx.hasKey) === 'simple') return { ...base, montage: 'simple', ...(o.auto_settings ? { auto_settings: false } : {}) }
  return { ...base, montage: 'ai', auto_settings: true, ...(ctx.auto ? { auto_schedule: ctx.auto } : {}) }
}

export const AUTO_PLATFORMS: readonly AutoPlatform[] = ['tiktok', 'youtube', 'instagram', 'facebook']
const isAutoPlatform = (p: string): p is AutoPlatform => (AUTO_PLATFORMS as readonly string[]).includes(p)
/** Clé d'un compte dans les préférences (« tiktok:12 »). */
export const accountKey = (a: { platform: string; id: number }): string => `${a.platform}:${a.id}`

/** Case « Programmer automatiquement ». Les réglages TikTok ne sont jamais gardés sur l'appareil : TikTok veut une
 *  visibilité choisie à chaque fois, sans valeur proposée. */
export interface AutoPrefs {
  on: boolean; picked: string[]; perDay: number; from: string; to: string
  privacy: TikTokPrivacy | ''; comment: boolean; duet: boolean; stitch: boolean; aigc: boolean
}
export const DEFAULT_AUTO_PREFS: Readonly<AutoPrefs> = {
  on: false, picked: [], perDay: 3, from: '09:00', to: '21:00', privacy: '', comment: false, duet: false, stitch: false, aigc: false,
}

/** Préférences gardées sur l'appareil : chaque valeur illisible prend sa valeur par défaut. */
export function parseAutoPrefs(raw: string | null): AutoPrefs {
  const r = parseJson(raw)
  const o = (r && typeof r === 'object' ? r : {}) as Record<string, unknown>
  const d = DEFAULT_AUTO_PREFS
  return {
    ...d,
    on: typeof o.on === 'boolean' ? o.on : d.on,
    picked: Array.isArray(o.picked) ? o.picked.filter((x): x is string => typeof x === 'string' && /^[a-z]+:\d+$/.test(x)) : [],
    perDay: typeof o.perDay === 'number' && Number.isInteger(o.perDay) && o.perDay >= 1 && o.perDay <= 24 ? o.perDay : d.perDay,
    from: typeof o.from === 'string' && HHMM.test(o.from) ? o.from : d.from,
    to: typeof o.to === 'string' && HHMM.test(o.to) ? o.to : d.to,
  }
}
/** Ce qui se garde sur l'appareil (sans les réglages TikTok). */
export const storedAutoPrefs = (p: AutoPrefs): string => JSON.stringify({ on: p.on, picked: p.picked, perDay: p.perDay, from: p.from, to: p.to })

export const AUTO_PROBLEM = { privacy: 'TikTok : choisissez qui peut voir les clips.' } as const

/** Ce qui empêche de lancer avec la case cochée (mêmes règles que l'API, qui refuse en 422). */
export function autoScheduleProblems(p: AutoPrefs, chosen: readonly { platform: string; org_id?: number | null }[]): string[] {
  if (!p.on) return []
  const out: string[] = []
  if (!chosen.length) out.push(SERIES_PROBLEM.noAccount)
  if (!HHMM.test(p.from) || !HHMM.test(p.to) || toMin(p.to) - toMin(p.from) < SERIES_MIN_RANGE_MIN) out.push(SERIES_PROBLEM.range)
  if (new Set(chosen.map(a => a.org_id ?? null)).size > 1) out.push(SERIES_PROBLEM.spaces)
  if (chosen.some(a => a.platform === 'tiktok') && !p.privacy) out.push(AUTO_PROBLEM.privacy)
  return out
}

/** Option `auto_schedule` envoyée, null si la case est décochée ; `tz` = fuseau IANA de l'appareil. */
export function autoSchedulePayload(p: AutoPrefs, chosen: readonly { platform: string; id: number; org_id?: number | null }[], tz: string): AutoSchedule | null {
  if (!p.on) return null
  const accounts = chosen.flatMap(a => isAutoPlatform(a.platform) ? [{ platform: a.platform, account_id: a.id }] : [])
  const tiktok = accounts.some(a => a.platform === 'tiktok') && p.privacy
    ? { tiktok: { privacy_level: p.privacy, allow_comment: p.comment, allow_duet: p.duet, allow_stitch: p.stitch, is_aigc: p.aigc } } : {}
  return { org_id: chosen[0]?.org_id ?? null, accounts, per_day: p.perDay, from: p.from, to: p.to, tz, ...tiktok }
}

export const deviceTimeZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'

/** Choix TikTok communs aux comptes choisis : visibilités proposées par tous (ordre du premier), interactions coupées
 *  chez au moins un créateur. */
export function tiktokChoices(creators: readonly { privacy_level_options: string[]; comment_disabled: boolean; duet_disabled: boolean; stitch_disabled: boolean }[]):
  { privacy: string[]; commentOff: boolean; duetOff: boolean; stitchOff: boolean } {
  const [first, ...rest] = creators
  return {
    privacy: (first?.privacy_level_options || []).filter(p => rest.every(c => c.privacy_level_options.includes(p))),
    commentOff: creators.some(c => c.comment_disabled), duetOff: creators.some(c => c.duet_disabled), stitchOff: creators.some(c => c.stitch_disabled),
  }
}

/** Texte à `{variables}`, sans ton. */
export interface TextVars { text: string; vars: Record<string, string | number> }

export const AI_SETTING_LABEL: Record<keyof AiSettings, string> = {
  duration: 'Durée', style: 'Sous-titres', sub_bottom: 'Bas des sous-titres', hook_top: 'Haut de l’accroche', framing: 'Cadrage', tracking: 'Suivi des éléments',
}
const AI_SETTING_ORDER: (keyof AiSettings)[] = ['duration', 'style', 'sub_bottom', 'hook_top', 'framing', 'tracking']

/** Réglages choisis par l'IA, dans l'ordre d'affichage, avec leur raison. */
export function aiSettingRows(s: AiSettings | null | undefined): { key: keyof AiSettings; label: string; value: TextVars; reason: string }[] {
  if (!s) return []
  const text = (key: keyof AiSettings, v: unknown): TextVars => {
    if (key === 'duration' && typeof v === 'number') return { text: '{n} s', vars: { n: Math.round(v) } }
    if ((key === 'sub_bottom' || key === 'hook_top') && typeof v === 'number') return { text: '{n} % depuis le haut', vars: { n: Math.round(v * 100) } }
    if (key === 'style') return { text: STYLE_LABEL[v as keyof typeof STYLE_LABEL] ?? String(v), vars: {} }
    if (key === 'framing') return { text: LAYOUT_LABEL[v as keyof typeof LAYOUT_LABEL] ?? String(v), vars: {} }
    if (key === 'tracking') return { text: v ? 'Oui' : 'Non', vars: {} }
    return { text: String(v), vars: {} }
  }
  return AI_SETTING_ORDER.flatMap(key => {
    const c = s[key]
    return c ? [{ key, label: AI_SETTING_LABEL[key], value: text(key, c.value), reason: c.reason || '' }] : []
  })
}

export const REVIEW_PROBLEM_LABEL: Record<ReviewProblemKind, string> = {
  face_cut: 'Visage coupé', sub_on_face: 'Sous-titre sur un visage', sub_on_text: 'Sous-titre sur du texte affiché',
  app_zone: 'Élément sous l’interface des applis', empty_band: 'Bande ou zone vide', subject_lost: 'Sujet perdu', other: 'Autre problème',
}

/** Pastille de la relecture par l'IA ; « À revoir » = encore mauvais après la correction, ou relecture impossible. */
export function reviewBadge(r: AiReview | null | undefined): { label: string; tone: Tone } | null {
  if (!r) return null
  if (r.pending) return { label: 'Correction en cours', tone: 'info' }
  if (r.ok) return { label: r.fixed ? 'Relu par l’IA, corrigé' : 'Relu par l’IA', tone: 'ok' }
  return { label: 'À revoir', tone: 'warn' }
}

/** Problèmes vus à la relecture ; type inconnu → « Autre problème » ; relecture impossible en dernier. */
export function reviewProblems(r: AiReview | null | undefined): { label: string; detail: string }[] {
  if (!r) return []
  const out = (r.problems || []).map(p => ({ label: REVIEW_PROBLEM_LABEL[p.kind] ?? REVIEW_PROBLEM_LABEL.other, detail: p.detail || '' }))
  return r.error ? [...out, { label: 'Relecture impossible', detail: r.error }] : out
}

/** Ligne de la programmation automatique sous un clip ; `at` est la date à formater en `{date}`. */
export function autoScheduleLine(a: ClipAutoSchedule | null | undefined): (Phrase & { at: string | null }) | null {
  if (!a) return null
  if (a.state === 'scheduled') return { text: 'Programmé automatiquement le {date}', vars: {}, tone: 'info', at: a.at || null }
  if (a.state === 'already') return { text: 'Déjà programmé dans le planning', vars: {}, tone: 'info', at: null }
  if (a.state === 'review') return { text: 'À revoir, pas programmé : {reason}', vars: { reason: a.reason || 'la relecture a trouvé un problème' }, tone: 'warn', at: null }
  return { text: 'Programmation ratée : {reason}', vars: { reason: a.reason || 'raison inconnue' }, tone: 'danger', at: null }
}

/** Textes de chaque plateforme, champs vides omis. */
export function platformTexts(t: ClipTexts | null | undefined): { platform: AutoPlatform; label: string; fields: { label: string; value: string }[] }[] {
  if (!t) return []
  const rows: [AutoPlatform, [string, string | undefined][]][] = [
    ['tiktok', [['Légende', t.tiktok?.caption], ['Hashtags', t.tiktok?.hashtags?.join(' ')]]],
    ['youtube', [['Titre', t.youtube?.title], ['Description', t.youtube?.description], ['Mots-clés', t.youtube?.tags?.join(', ')]]],
    ['instagram', [['Légende', t.instagram?.caption]]],
    ['facebook', [['Description', t.facebook?.description]]],
  ]
  return rows.flatMap(([platform, fields]) => {
    const kept = fields.flatMap(([label, value]) => value?.trim() ? [{ label, value: value.trim() }] : [])
    return kept.length ? [{ platform, label: platformDef(platform).label, fields: kept }] : []
  })
}

/** Miniature à montrer : clip créé avec une miniature de la programmation automatique. */
export const hasCover = (c: Pick<Clip, 'status' | 'cover'>): boolean => c.status === 'done' && !!c.cover
