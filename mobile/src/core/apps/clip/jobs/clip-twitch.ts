// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-twitch.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Twitch dans Clip Maker → Nouveau : clips de la chaîne (tous auteurs) et streams, projet depuis des clips ou un passage
// de stream, copies des streams sur le serveur. Commun au site et à l'app (contrat : docs/PROTO_CUT.md, « Twitch »).
// Sans interface ; libellés en français, traduits par le t() de chaque projet.
import { CLIP_BASE, fmtSize, fmtTime } from './clip.ts'
import type { Job, Options, QuotaLimitKey, Tone } from './clip.ts'
import { twitchErrorLabel, type TwitchAccount } from '../../../socle/twitch.ts'

// --------------------------------------------------------------------------- contrat

export type TwitchPeriod = '7d' | '30d' | 'all'
export type TwitchVideoType = 'archive' | 'highlight' | 'upload'
/** États rendus par l'API ; `error` et `removed` sont des états internes des copies, lus aussi par prudence. */
export type TwitchCopyState = 'none' | 'queued' | 'downloading' | 'ready' | 'expired' | 'skipped_disk' | 'error' | 'removed'

/** Clip de la chaîne ; jamais d'adresse de fichier (elle est demandée au téléchargement). */
export interface TwitchClip {
  id: string; title: string; creator_name: string; views: number; duration: number; created_at: string | null
  thumbnail_url: string | null; url: string | null; has_job: boolean; job_id: string | null
}
/** Copie d'un stream sur le serveur : `progress` de 0 à 1 pendant le téléchargement, `note` = dernière erreur. */
export interface TwitchCopy { state: TwitchCopyState; bytes: number; keep_until: string | null; progress: number | null; note: string | null }
/** Stream, temps fort ou vidéo importée ; `live` : stream en cours ; `gone` : effacé par Twitch. */
export interface TwitchVideo {
  id: string; type: TwitchVideoType; title: string; url: string; thumbnail_url: string | null; duration: number
  created_at: string | null; view_count: number; expires_at: string | null; live: boolean; gone: boolean; has_job: boolean
  copy: TwitchCopy
}
/** Page d'une liste ; `cursor` se renvoie dans `after` pour la suivante, null à la fin. */
export interface TwitchPage<T> { items: T[]; cursor: string | null }
/** POST /twitch/clips/jobs : projets créés ; `refused` : clips non lancés faute de limite. */
export interface TwitchClipJobs {
  items: Job[]
  refused: { count: number; code: 'clip_quota'; message: string; limit: QuotaLimitKey | 'uploads' } | null
}
export type TwitchClipJobsBody = Partial<Options> & { account_id: number; clip_ids: string[] }
/** Passage en secondes depuis le début du stream. */
export type TwitchVodJobBody = Partial<Options> & { account_id: number; start: number; end: number }
/** `fetch_auto` faux : la récupération automatique ne tourne jamais pour cette personne (réservée aux admins de CM). */
export interface TwitchStorageAccount { account_id: number; fetch: boolean; fetch_auto: boolean; copies: number; used_bytes: number }
/** Plafond et conservation valent pour tout le serveur ; `used_bytes` : copies des chaînes de la personne. */
export interface TwitchStorage { max_bytes: number; keep_days: number; used_bytes: number; accounts: TwitchStorageAccount[] }

// --------------------------------------------------------------------------- adresses

const seg = (s: string) => encodeURIComponent(s)
const qs = (p: Record<string, string | number | null | undefined>) => Object.entries(p)
  .filter(([, v]) => v !== undefined && v !== null && v !== '')
  .map(([k, v]) => `${seg(k)}=${seg(String(v))}`).join('&')

export const twitchClipsPath = (q: { account_id: number; period: TwitchPeriod; after?: string | null }) =>
  `${CLIP_BASE}/twitch/clips?${qs(q)}`
export const twitchVideosPath = (q: { account_id: number; type?: 'all' | TwitchVideoType; after?: string | null }) =>
  `${CLIP_BASE}/twitch/videos?${qs(q)}`
export const twitchClipJobsPath = () => `${CLIP_BASE}/twitch/clips/jobs`
export const twitchVideoJobsPath = (videoId: string) => `${CLIP_BASE}/twitch/videos/${seg(videoId)}/jobs`
/** Sans id : copies et plafond (GET) ; avec un id : interrupteur de la chaîne (PUT `{fetch}`). */
export const twitchStoragePath = (accountId?: number) => `${CLIP_BASE}/twitch/storage${accountId === undefined ? '' : `/${accountId}`}`

// --------------------------------------------------------------------------- chaîne et clips

/** Chaîne affichée : celle choisie si elle est encore connectée, sinon la première en état, sinon la première. */
export function pickTwitchAccount(accounts: readonly Pick<TwitchAccount, 'id' | 'status'>[], current: number | null): number | null {
  if (current != null && accounts.some(a => a.id === current)) return current
  return (accounts.find(a => a.status === 'ok') ?? accounts[0])?.id ?? null
}

export const TWITCH_PERIODS: readonly [TwitchPeriod, string][] = [['7d', '7 derniers jours'], ['30d', '30 derniers jours'], ['all', 'Depuis toujours']]
export const TWITCH_DEFAULT_PERIOD: TwitchPeriod = '30d'

/** Clips lancés ensemble au plus (limite de Twitch pour les fichiers des clips). */
export const TWITCH_CLIPS_MAX = 10
export const TWITCH_CLIPS_FULL = '10 clips au plus par lancement.'

/** Coche ou décoche un clip ; au-delà du maximum, la sélection ne change pas. */
export function toggleClip(selected: readonly string[], id: string, max = TWITCH_CLIPS_MAX): string[] {
  if (selected.includes(id)) return selected.filter(x => x !== id)
  return selected.length >= max ? [...selected] : [...selected, id]
}
export const canCheckClip = (selected: readonly string[], id: string, max = TWITCH_CLIPS_MAX): boolean =>
  selected.includes(id) || selected.length < max

/** Ce que lance la feuille « Nouveau projet » : des clips (un projet chacun) ou un passage d'un stream (secondes). */
export type TwitchLaunch =
  | { kind: 'clips'; account_id: number; clips: TwitchClip[] }
  | { kind: 'vod'; account_id: number; video: TwitchVideo; start: number; end: number }

/** Titre de la feuille de lancement. */
export function launchTitle(l: TwitchLaunch): { text: string; vars: Record<string, string | number> } {
  if (l.kind === 'vod') {
    const vars = { start: fmtClock(l.start), end: fmtClock(l.end) }
    return l.video.title ? { text: 'Passage {start}–{end} de « {title} »', vars: { ...vars, title: l.video.title } } : { text: 'Passage {start}–{end} du stream', vars }
  }
  return l.clips.length > 1 ? { text: '{n} clips Twitch : un projet par clip', vars: { n: l.clips.length } } : { text: '1 clip Twitch : un projet', vars: {} }
}

/** Clips non lancés après une limite atteinte en route, avec la raison donnée par l'API. */
export function refusedLine(refused: TwitchClipJobs['refused']): { text: string; vars: Record<string, string | number> } | null {
  if (!refused || refused.count <= 0) return null
  return refused.count > 1
    ? { text: '{n} clips non lancés : {message}', vars: { n: refused.count, message: refused.message } }
    : { text: '1 clip non lancé : {message}', vars: { message: refused.message } }
}

// --------------------------------------------------------------------------- streams

export const TWITCH_TYPE_LABEL: Record<TwitchVideoType, string> = { archive: 'Stream', highlight: 'Temps fort', upload: 'Vidéo importée' }

const DAY_MS = 86_400_000
const ARCHIVE_DAYS = 7
const PARTNER_ARCHIVE_DAYS = 60

/** Date d'effacement par Twitch : celle de l'API, sinon 7 jours après un stream (60 pour une chaîne partenaire) ; les
 *  temps forts et vidéos importées restent (null). */
export function videoExpiry(v: Pick<TwitchVideo, 'type' | 'created_at'> & { expires_at?: string | null }, broadcasterType: string): string | null {
  if (v.expires_at) return v.expires_at
  const created = v.created_at ? Date.parse(v.created_at) : NaN
  if (v.type !== 'archive' || Number.isNaN(created)) return null
  const days = broadcasterType === 'partner' ? PARTNER_ARCHIVE_DAYS : ARCHIVE_DAYS
  return new Date(created + days * DAY_MS).toISOString()
}

/** Jours entiers qui restent avant une date (0 le dernier jour), null si la date est passée ou illisible. */
export function daysLeft(iso: string | null | undefined, now = Date.now()): number | null {
  const at = iso ? Date.parse(iso) : NaN
  if (Number.isNaN(at) || at <= now) return null
  return Math.floor((at - now) / DAY_MS)
}

export interface TwitchLine { text: string; vars: Record<string, string | number>; tone: Tone }

/** Échéance d'effacement d'un stream par Twitch ; orange à 2 jours ou moins. */
export function expiryLine(iso: string | null | undefined, now = Date.now()): TwitchLine | null {
  if (!iso) return null
  const n = daysLeft(iso, now)
  if (n == null) return { text: 'Délai de Twitch dépassé', vars: {}, tone: 'muted' }
  if (n === 0) return { text: 'Effacé par Twitch dans moins d’un jour', vars: {}, tone: 'warn' }
  return { text: n > 1 ? 'Effacé par Twitch dans {n} jours' : 'Effacé par Twitch dans 1 jour', vars: { n }, tone: n <= 2 ? 'warn' : 'muted' }
}

export interface CopyView extends TwitchLine { note: string | null }

/** État affiché de la copie d'un stream ; une copie en erreur se lit « pas de copie », avec l'erreur en note. */
export function copyView(copy: TwitchCopy | null | undefined, now = Date.now()): CopyView {
  const note = copy?.note || null
  switch (copy?.state) {
    case 'queued': return { text: 'Copie prévue sur le serveur', vars: {}, tone: 'info', note }
    case 'downloading':
      return copy.progress == null
        ? { text: 'Copie en cours', vars: {}, tone: 'info', note: null }
        : { text: 'Copie en cours ({pct} %)', vars: { pct: Math.round(Math.min(1, Math.max(0, copy.progress)) * 100) }, tone: 'info', note: null }
    case 'ready': {
      const size = fmtSize(copy.bytes) || '–'
      const n = daysLeft(copy.keep_until, now)
      return n == null
        ? { text: 'Copie prête ({size})', vars: { size }, tone: 'ok', note: null }
        : { text: 'Copie prête ({size}), gardée encore {n} j', vars: { size, n }, tone: 'ok', note: null }
    }
    case 'expired': return { text: 'Effacé par Twitch, sans copie', vars: {}, tone: 'danger', note }
    case 'skipped_disk': return { text: 'Pas copié : place insuffisante sur le serveur', vars: {}, tone: 'warn', note }
    case 'removed': return { text: 'Copie effacée du serveur', vars: {}, tone: 'muted', note }
    default: return { text: 'Pas de copie sur le serveur', vars: {}, tone: 'muted', note }
  }
}

/** Un passage de ce stream peut devenir un projet ; sinon la raison. */
export function videoUsable(v: Pick<TwitchVideo, 'live' | 'gone' | 'copy'>): { ok: true } | { ok: false; reason: string } {
  if (v.live) return { ok: false, reason: 'En direct : utilisable une fois le stream terminé.' }
  if ((v.gone || v.copy.state === 'expired') && v.copy.state !== 'ready') return { ok: false, reason: 'Effacé par Twitch et sans copie sur le serveur.' }
  return { ok: true }
}

// --------------------------------------------------------------------------- temps et passage

/** « 75 » → « 1:15 », 3725 → « 1:02:05 » (secondes entières). */
export const fmtClock = (sec: number): string => fmtTime(Math.max(0, Math.floor(sec)))

/** « m:ss » ou « h:mm:ss » → secondes ; null si illisible. */
export function parseClock(text: string): number | null {
  const s = text.trim()
  const ms = /^(\d{1,4}):([0-5]\d)$/.exec(s)
  if (ms) return Number(ms[1]) * 60 + Number(ms[2])
  const hms = /^(\d{1,3}):([0-5]\d):([0-5]\d)$/.exec(s)
  if (hms) return Number(hms[1]) * 3600 + Number(hms[2]) * 60 + Number(hms[3])
  return null
}

/** Passage proposé à l'ouverture : du début, sur la durée permise ou tout le stream s'il est plus court. */
export function defaultPassage(duration: number, maxMin: number): { start: string; end: string } {
  const end = duration > 0 ? Math.min(duration, maxMin * 60) : maxMin * 60
  return { start: fmtClock(0), end: fmtClock(end) }
}

export type PassageCheck = { ok: true; start: number; end: number } | { ok: false; text: string; vars: Record<string, string | number> }

/** Mêmes règles que POST /twitch/videos/{id}/jobs : début < fin, durée ≤ `max_source_min`, fin dans le stream (1 s
 *  de marge : la durée de Twitch est arrondie). */
export function checkPassage(input: { start: string; end: string }, ctx: { maxMin: number; duration?: number | null }): PassageCheck {
  const start = parseClock(input.start)
  if (start == null) return { ok: false, text: 'Début illisible : écrivez m:ss ou h:mm:ss.', vars: {} }
  const end = parseClock(input.end)
  if (end == null) return { ok: false, text: 'Fin illisible : écrivez m:ss ou h:mm:ss.', vars: {} }
  if (end <= start) return { ok: false, text: 'La fin du passage doit venir après son début.', vars: {} }
  if (end - start > ctx.maxMin * 60) {
    return { ok: false, text: 'Passage trop long ({n} min) : {max} min au plus (limite de Clip Maker).', vars: { n: Math.round((end - start) / 60), max: ctx.maxMin } }
  }
  if (ctx.duration && end > ctx.duration + 1) return { ok: false, text: 'Le passage dépasse la fin du stream ({end}).', vars: { end: fmtClock(ctx.duration) } }
  return { ok: true, start, end }
}

// --------------------------------------------------------------------------- erreurs

/** Refus propres aux listes et aux lancements ; les autres codes Twitch sont ceux de twitch.ts. `twitch_bad_passage`
 *  n'a pas de libellé : le message de l'API donne la limite. */
export const CLIP_TWITCH_ERROR_LABEL = {
  twitch_too_many_clips: TWITCH_CLIPS_FULL,
  twitch_bad_clip: 'Identifiant de clip Twitch invalide.',
  twitch_clip_not_found: 'Clip introuvable sur cette chaîne Twitch.',
  twitch_video_not_found: 'Stream introuvable sur cette chaîne Twitch.',
  twitch_vod_expired: 'Ce stream a été effacé par Twitch et le serveur n’en a pas de copie.',
} as const
type ClipTwitchCode = keyof typeof CLIP_TWITCH_ERROR_LABEL
const CODES: ReadonlySet<string> = new Set(Object.keys(CLIP_TWITCH_ERROR_LABEL))

/** Libellé (en français) d'une erreur d'un appel Twitch de Clip Maker, sinon null : l'écran affiche alors le message
 *  de l'erreur. */
export function clipTwitchErrorLabel(e: unknown): string | null {
  const data = e && typeof e === 'object' ? (e as { data?: unknown }).data : null
  const code = data && typeof data === 'object' ? (data as { code?: unknown }).code : null
  if (typeof code === 'string' && CODES.has(code)) return CLIP_TWITCH_ERROR_LABEL[code as ClipTwitchCode]
  return twitchErrorLabel(e)
}

// --------------------------------------------------------------------------- réglages

/** Place prise par les copies sur le plafond du serveur, et leur durée de conservation. */
export function storageLine(s: Pick<TwitchStorage, 'used_bytes' | 'max_bytes' | 'keep_days'>): { text: string; vars: Record<string, string | number>; ratio: number } {
  const ratio = s.max_bytes > 0 ? Math.min(1, s.used_bytes / s.max_bytes) : 0
  return {
    text: 'Copies des streams : {used} sur {max}, gardées {days} jours.',
    vars: { used: fmtSize(s.used_bytes) || '0 Mo', max: fmtSize(s.max_bytes) || '0 Mo', days: s.keep_days },
    ratio,
  }
}

export const TWITCH_FETCH_ADMIN_ONLY = 'La récupération automatique des streams est réservée aux admins de CM. Les clips et les passages restent utilisables.'

/** Interrupteur « Récupérer les nouveaux streams » : actif seulement si la récupération tourne pour cette personne ;
 *  sinon éteint, désactivé, avec la raison. */
export function fetchSwitch(a: Pick<TwitchStorageAccount, 'fetch' | 'fetch_auto'>): { on: boolean; disabled: boolean; note: string | null } {
  return a.fetch_auto ? { on: a.fetch, disabled: false, note: null } : { on: false, disabled: true, note: TWITCH_FETCH_ADMIN_ONLY }
}

/** Copies d'une chaîne : nombre et place prise. */
export function accountCopiesLine(a: Pick<TwitchStorageAccount, 'copies' | 'used_bytes'>): { text: string; vars: Record<string, string | number> } {
  if (!a.copies) return { text: 'Aucune copie de stream', vars: {} }
  const size = fmtSize(a.used_bytes) || '0 Mo'
  return a.copies > 1 ? { text: '{n} copies de streams ({size})', vars: { n: a.copies, size } } : { text: '1 copie de stream ({size})', vars: { size } }
}
