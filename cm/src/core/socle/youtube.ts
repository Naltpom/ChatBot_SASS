// FICHIER COPIÉ depuis shared/cm-core/socle/youtube.ts : ne le modifiez pas ici (node shared/sync.mjs).
// YouTube, commun au site (cm/) et à l'app (mobile/) : options d'une cible telles que le composeur les saisit et
// telles que l'API les attend, durée acceptée (Short, vidéo longue, chaîne non vérifiée), visibilité, avancement d'une
// vidéo envoyée à l'avance (`options.youtube_upload`), ce qui reste modifiable après la sortie. Mêmes règles que l'API
// (api/src/services/platforms/youtube.py). Les textes rendus sont des clés françaises, traduites par l'appelant (t()).

export const YT_TITLE_MAX = 100
export const YT_DESCRIPTION_MAX_BYTES = 5000
export const YT_TAGS_MAX = 500
export const YT_SHORT_MAX_SEC = 180
export const YT_LONG_MAX_SEC = 12 * 3600
export const YT_UNVERIFIED_MAX_SEC = 15 * 60
export const YT_PLAYLISTS_MAX = 5
export const YT_CAPTION_MAX_BYTES = 2 * 1024 * 1024
export const YT_CAPTION_EXTENSIONS: readonly string[] = ['srt', 'vtt']
export const YT_DEFAULT_CATEGORY = '10'

export type YouTubePrivacy = 'public' | 'unlisted' | 'private'
/** « Planifiée » : publique à la date `publishAt` (privée jusque-là chez YouTube). */
export type YouTubeVisibility = YouTubePrivacy | 'scheduled'
export type YouTubeLicense = 'youtube' | 'creativeCommon'
export type YouTubeKids = '' | 'yes' | 'no'
/** Relevé de la chaîne (GET /accounts → long_uploads) ; null : pas encore relevé. */
export type LongUploads = 'allowed' | 'eligible' | 'disallowed' | null
/** 'auto' : Short jusqu'à la limite des Shorts, vidéo longue au-delà. */
export type YouTubeFormat = 'auto' | 'short' | 'long'
/** Format à demander ('ask' : Short ou vidéo au choix), sinon celui qu'impose la durée ou le serveur. */
export type YouTubeFormatChoice = 'ask' | 'short' | 'long'
/** Playlist par son id YouTube, ou par son titre (créée si la chaîne ne l'a pas). */
export type YouTubePlaylistRef = { id: string } | { title: string }

export interface YouTubeOpts {
  title: string; description: string; tags: string; category: string
  language: string; audioLanguage: string
  visibility: YouTubeVisibility
  format: YouTubeFormat
  /** Date de sortie (ISO) d'une vidéo « planifiée » ; ignorée pour les autres visibilités. */
  publishAt: string
  license: YouTubeLicense; embeddable: boolean; publicStats: boolean
  kids: YouTubeKids; synthetic: boolean
  /** AAAA-MM-JJ, vide : non renseignée. */
  recordingDate: string
  paidPlacement: boolean; notify: boolean
  playlists: YouTubePlaylistRef[]
  firstComment: string
}

export interface YouTubeFeatures { youtube_long?: boolean; youtube_edit?: boolean; youtube_captions?: boolean; youtube_playlists?: boolean }
export interface YouTubeConfig {
  youtube_max_duration_sec?: number; youtube_long_max_duration_sec?: number
  features?: YouTubeFeatures | null
}

export const YT_VISIBILITIES: readonly [YouTubeVisibility, string][] = [
  ['public', 'Publique'], ['unlisted', 'Non répertoriée'], ['private', 'Privée'], ['scheduled', 'Planifiée'],
]
export const YT_LICENSES: readonly [YouTubeLicense, string][] = [
  ['youtube', 'Licence YouTube standard'], ['creativeCommon', 'Creative Commons – Attribution'],
]
/** Catégories que YouTube laisse choisir pour une vidéo (videoCategories assignables). */
export const YT_CATEGORIES: readonly [string, string][] = [
  ['1', 'Film et animation'], ['2', 'Auto et véhicules'], ['10', 'Musique'], ['15', 'Animaux'], ['17', 'Sports'],
  ['19', 'Voyages et événements'], ['20', 'Jeux vidéo'], ['22', 'Personnes et blogs'], ['23', 'Humour'],
  ['24', 'Divertissement'], ['25', 'Actualités et politique'], ['26', 'Vie pratique et style'], ['27', 'Éducation'],
  ['28', 'Science et technologie'], ['29', 'Associations et militantisme'],
]
/** Réglages de YouTube Studio que l'API ne permet pas d'écrire : à régler dans YouTube Studio. */
export const YT_STUDIO_ONLY: readonly string[] = [
  'Restriction d’âge', 'Autorisation et tri des commentaires', 'Première', 'Lieu de l’enregistrement',
]
export const YT_STUDIO_ONLY_HINT = 'L’API de YouTube ne permet pas de les régler : à faire dans YouTube Studio.'
export const YT_NOTIFY_FROZEN_HINT = 'Fixé à l’envoi de la vidéo : YouTube ne permet plus de le changer.'
export const YT_FORMATS: readonly [Exclude<YouTubeFormat, 'auto'>, string][] = [['short', 'Short'], ['long', 'Vidéo']]
export const YT_FORMAT_HINT = 'YouTube range lui-même en Short toute vidéo verticale ou carrée de 3 min au plus, même en « Vidéo ».'

export const visibilityLabel = (v: string): string => YT_VISIBILITIES.find(([k]) => k === v)?.[1] ?? v
export const licenseLabel = (v: string): string => YT_LICENSES.find(([k]) => k === v)?.[1] ?? v
export const categoryLabel = (v: string): string => YT_CATEGORIES.find(([k]) => k === v)?.[1] ?? v
/** Visibilités proposées : « planifiée » n'existe que pour une vidéo jamais publiée. */
export const visibilityChoices = (released: boolean): readonly [YouTubeVisibility, string][] =>
  (released ? YT_VISIBILITIES.filter(([k]) => k !== 'scheduled') : YT_VISIBILITIES)

export const defaults = (): YouTubeOpts => ({
  title: '', description: '', tags: '', category: YT_DEFAULT_CATEGORY, language: '', audioLanguage: '',
  visibility: 'public', format: 'auto', publishAt: '', license: 'youtube', embeddable: true, publicStats: true, kids: '',
  synthetic: false, recordingDate: '', paidPlacement: false, notify: true, playlists: [], firstComment: '',
})

const str = (x: unknown) => (typeof x === 'string' ? x : undefined)
const bool = (x: unknown) => (typeof x === 'boolean' ? x : undefined)
const isPrivacy = (x: unknown): x is YouTubePrivacy => x === 'public' || x === 'unlisted' || x === 'private'
const isLicense = (x: unknown): x is YouTubeLicense => x === 'youtube' || x === 'creativeCommon'
const isFormat = (x: unknown): x is YouTubeFormat => x === 'short' || x === 'long'

function playlistsFromApi(v: unknown): YouTubePlaylistRef[] | undefined {
  if (!Array.isArray(v)) return undefined
  return v.flatMap((p): YouTubePlaylistRef[] => {
    const o = (p && typeof p === 'object' ? p : {}) as Record<string, unknown>
    const id = str(o.id)?.trim(), title = str(o.title)?.trim()
    return id ? [{ id }] : title ? [{ title }] : []
  })
}

/** Options d'une cible (Target.options, ou options réutilisées) → saisie du composeur ; absentes : `b`. */
export function fromApi(v: Record<string, unknown>, b: YouTubeOpts = defaults()): YouTubeOpts {
  const publishAt = str(v.publish_at)
  const privacy = isPrivacy(v.privacy_status) ? v.privacy_status : undefined
  const category = typeof v.category_id === 'number' ? String(v.category_id) : str(v.category_id)
  return {
    title: str(v.title) ?? b.title, description: str(v.description) ?? b.description,
    tags: Array.isArray(v.tags) ? v.tags.map(String).join(', ') : b.tags,
    category: category ?? b.category,
    language: str(v.default_language) ?? b.language, audioLanguage: str(v.default_audio_language) ?? b.audioLanguage,
    visibility: publishAt ? 'scheduled' : privacy ?? b.visibility, publishAt: publishAt ?? b.publishAt,
    format: isFormat(v.format) ? v.format : v.format === null ? 'auto' : b.format,
    license: isLicense(v.license) ? v.license : b.license,
    embeddable: bool(v.embeddable) ?? b.embeddable, publicStats: bool(v.public_stats_viewable) ?? b.publicStats,
    kids: typeof v.made_for_kids === 'boolean' ? (v.made_for_kids ? 'yes' : 'no') : b.kids,
    synthetic: bool(v.synthetic_media) ?? b.synthetic,
    recordingDate: str(v.recording_date)?.slice(0, 10) ?? b.recordingDate,
    paidPlacement: bool(v.paid_product_placement) ?? b.paidPlacement, notify: bool(v.notify_subscribers) ?? b.notify,
    playlists: playlistsFromApi(v.playlists) ?? b.playlists, firstComment: str(v.first_comment) ?? b.firstComment,
  }
}

export const splitTags = (tags: string): string[] => tags.split(',').map(s => s.trim().replace(/^#+/, '')).filter(Boolean)

/** Saisie → options de l'API. Un champ vide part à null : l'API revient au texte commun du post ou au réglage de la
 *  chaîne (PATCH /targets fusionne les options, une clé absente n'y changerait rien). Public enfant non indiqué : null,
 *  que l'API refuse comme le composeur. Format automatique : absent, la saisie ne revient jamais à l'automatique. */
export function toApi(y: YouTubeOpts): Record<string, unknown> {
  const scheduled = y.visibility === 'scheduled'
  return {
    title: y.title.trim() || null, description: y.description.trim() ? y.description : null,
    tags: splitTags(y.tags), category_id: y.category,
    default_language: y.language.trim() || null, default_audio_language: y.audioLanguage.trim() || null,
    privacy_status: scheduled ? 'public' : y.visibility, publish_at: scheduled ? y.publishAt || null : null,
    ...(y.format === 'auto' ? {} : { format: y.format }),
    license: y.license, embeddable: y.embeddable, public_stats_viewable: y.publicStats,
    made_for_kids: y.kids ? y.kids === 'yes' : null, synthetic_media: y.synthetic, recording_date: y.recordingDate || null,
    paid_product_placement: y.paidPlacement, notify_subscribers: y.notify,
    playlists: y.playlists.map(p => ('id' in p ? { id: p.id } : { title: p.title })),
    first_comment: y.firstComment.trim() || null,
  }
}

/** Vidéo longue acceptée par le serveur : annoncée par /config (fonction ou limite). */
export const longVideosOn = (config: YouTubeConfig | null | undefined): boolean =>
  config?.features?.youtube_long === true || typeof config?.youtube_long_max_duration_sec === 'number'

const shortMax = (config: YouTubeConfig | null | undefined): number => config?.youtube_max_duration_sec || YT_SHORT_MAX_SEC

/** Durée refusée par YouTube pour cette chaîne et ce format, ou null. Chaîne pas encore relevée : la limite des chaînes
 *  non vérifiées ne s'applique pas, YouTube tranche à l'envoi. */
export function durationProblem(duration: number | null | undefined, config: YouTubeConfig | null | undefined, longUploads: LongUploads | undefined,
  format: YouTubeFormat = 'auto'): string | null {
  if (duration == null) return null
  if (!longVideosOn(config)) return duration > shortMax(config) ? 'vidéo trop longue pour un Short (3 min au plus).' : null
  if (format === 'short' && duration > shortMax(config)) return 'un Short dure 3 min au plus : choisissez « Vidéo ».'
  if (duration > (config?.youtube_long_max_duration_sec || YT_LONG_MAX_SEC)) return 'vidéo trop longue pour YouTube (12 h au plus).'
  if (duration > YT_UNVERIFIED_MAX_SEC && (longUploads === 'eligible' || longUploads === 'disallowed')) {
    return 'chaîne YouTube non vérifiée : 15 min au plus (vérification dans YouTube Studio).'
  }
  return null
}

/** Vidéo longue (choisie, ou au-delà de la limite des Shorts) : lien `watch?v=`, miniature choisie. */
export const isLongVideo = (duration: number | null | undefined, config?: YouTubeConfig | null, format: YouTubeFormat = 'auto'): boolean =>
  format === 'long' || (format === 'auto' && duration != null && duration > shortMax(config))

/** Short ou vidéo au choix pour une vidéo de la durée d'un Short, si le serveur accepte les vidéos longues ; au-delà :
 *  vidéo. Durée inconnue : au choix. */
export function formatChoices(duration: number | null | undefined, config: YouTubeConfig | null | undefined): YouTubeFormatChoice {
  if (!longVideosOn(config)) return 'short'
  return duration != null && duration > shortMax(config) ? 'long' : 'ask'
}

/** Choix à montrer : possible, ou Short demandé au-delà de sa limite (refusé, à corriger en « Vidéo »). */
export const formatAsked = (format: YouTubeFormat, choice: YouTubeFormatChoice): boolean =>
  choice === 'ask' || (choice === 'long' && format === 'short')

/** Format qui partira : celui choisi, sinon Short jusqu'à la limite. */
export function chosenFormat(format: YouTubeFormat, choice: YouTubeFormatChoice): Exclude<YouTubeFormat, 'auto'> {
  if (choice === 'short') return 'short'
  if (format !== 'auto') return format
  return choice === 'long' ? 'long' : 'short'
}

/** Longueur des mots-clés comptée par YouTube : virgules entre eux, guillemets autour d'un mot-clé à espaces. */
export const tagsLength = (tags: readonly string[]): number =>
  tags.reduce((n, t) => n + t.length + (t.includes(' ') ? 2 : 0), 0) + Math.max(tags.length - 1, 0)

const LANG = /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$/
const utf8Length = (s: string) => new TextEncoder().encode(s).length

export interface YouTubeProblemCtx { duration: number | null | undefined; config: YouTubeConfig | null | undefined; longUploads?: LongUploads }

/** Saisie refusée par l'API (mêmes contrôles), en clés françaises. */
export function youtubeProblems(y: YouTubeOpts, ctx: YouTubeProblemCtx): string[] {
  const out: string[] = []
  if (!y.kids) out.push('indiquez si la vidéo est conçue pour les enfants.')
  const d = durationProblem(ctx.duration, ctx.config, ctx.longUploads ?? null, y.format)
  if (d) out.push(d)
  if (y.title.trim().length > YT_TITLE_MAX) out.push('titre YouTube trop long (100 caractères au plus).')
  if (utf8Length(y.description) > YT_DESCRIPTION_MAX_BYTES) out.push('description YouTube trop longue (5 000 octets au plus).')
  if (/[<>]/.test(y.title) || /[<>]/.test(y.description) || /[<>]/.test(y.tags)) out.push('YouTube refuse les signes < et >.')
  if (tagsLength(splitTags(y.tags)) > YT_TAGS_MAX) out.push('mots-clés YouTube trop longs (500 caractères au plus).')
  if ([y.language, y.audioLanguage].some(l => l.trim() && !LANG.test(l.trim()))) out.push('langue invalide (code comme « fr », « en » ou « pt-BR »).')
  if (y.visibility === 'scheduled' && !y.publishAt) out.push('indiquez la date de sortie de la vidéo planifiée.')
  if (y.playlists.length > YT_PLAYLISTS_MAX) out.push('5 playlists au plus.')
  return out
}

/** Fichier de sous-titres refusé (format, poids), ou null. */
export function captionProblem(file: { name: string; size: number }): string | null {
  const ext = (/\.([a-z0-9]+)$/i.exec(file.name)?.[1] || '').toLowerCase()
  if (!YT_CAPTION_EXTENSIONS.includes(ext)) return 'sous-titres .srt ou .vtt seulement.'
  if (file.size > YT_CAPTION_MAX_BYTES) return 'fichier de sous-titres trop lourd (2 Mo au plus).'
  return null
}

export type YouTubeCaptionState = 'pending' | 'sent' | 'failed'
export type YouTubePlaylistState = 'pending' | 'added' | 'failed'
export type YouTubeFirstCommentState = 'pending' | 'posted' | 'refused'
/** `error` : refus de YouTube, ou blocage (chaîne à reconnecter, erreur passagère retentée) quand l'état reste `pending`. */
export interface YouTubeCaption { language: string; name?: string | null; state?: YouTubeCaptionState | null; error?: string | null }
export interface YouTubePlaylistProgress { id?: string | null; title?: string | null; state?: YouTubePlaylistState | null; error?: string | null }
export interface YouTubeFirstComment { state?: YouTubeFirstCommentState | null; notice?: string | null; error?: string | null }
export interface YouTubeUpload {
  /** `uploading` : envoi en cours ; `sent` : reçue, YouTube la traite ; `processed` : prête. */
  state?: 'uploading' | 'sent' | 'processed' | null
  video_id?: string | null; publish_at?: string | null; studio_url?: string | null
  /** Dernière relecture de YouTube Studio (ISO). */
  checked_at?: string | null
  notice?: string | null; retry_at?: string | null
  age_restricted?: boolean | null
  captions?: YouTubeCaption[] | null
  playlists?: YouTubePlaylistProgress[] | null
  first_comment?: YouTubeFirstComment | null
  first_comment_id?: string | null
}

export const youtubeUpload = (options: Record<string, unknown> | null | undefined): YouTubeUpload | null => {
  const u = options?.youtube_upload
  return u && typeof u === 'object' && !Array.isArray(u) ? (u as YouTubeUpload) : null
}

export type YouTubeItemTone = 'ok' | 'muted' | 'warn' | 'danger'
export interface YouTubeItemStatus {
  /** Clé française de l'état, traduite par l'appelant. */
  label: string
  tone: YouTubeItemTone
  /** Message de cm ou de YouTube (refus, chaîne à reconnecter, épinglage à faire), passé tel quel à t(). */
  detail: string | null
}
export const YT_CAPTION_STATE_TEXT: Record<YouTubeCaptionState, string> = {
  pending: 'En attente d’envoi à YouTube', sent: 'Envoyés à YouTube', failed: 'Refusés par YouTube',
}
export const YT_PLAYLIST_STATE_TEXT: Record<YouTubePlaylistState, string> = {
  pending: 'Ajout en attente', added: 'Vidéo ajoutée', failed: 'Refusée par YouTube',
}
export const YT_FIRST_COMMENT_STATE_TEXT: Record<YouTubeFirstCommentState, string> = {
  pending: 'Posté à la sortie de la vidéo', posted: 'Premier commentaire posté', refused: 'Premier commentaire non posté',
}

const text = (x: unknown): string | null => (typeof x === 'string' && x.trim() ? x : null)

// Un état inconnu se lit comme « en attente » ; une attente avec un message est bloquée ou retentée plus tard.
function itemStatus<S extends string>(state: unknown, texts: Record<S, string>, done: S, detail: string | null): YouTubeItemStatus {
  const s = (typeof state === 'string' && state in texts ? state : 'pending') as S
  const tone: YouTubeItemTone = s === done ? 'ok' : s !== 'pending' ? 'danger' : detail ? 'warn' : 'muted'
  return { label: texts[s], tone, detail }
}

export const captionStatus = (c: YouTubeCaption): YouTubeItemStatus =>
  itemStatus(c.state, YT_CAPTION_STATE_TEXT, 'sent', text(c.error))
export const playlistStatus = (p: YouTubePlaylistProgress): YouTubeItemStatus =>
  itemStatus(p.state, YT_PLAYLIST_STATE_TEXT, 'added', text(p.error))
export const firstCommentStatus = (f: YouTubeFirstComment): YouTubeItemStatus =>
  itemStatus(f.state, YT_FIRST_COMMENT_STATE_TEXT, 'posted', text(f.error) ?? text(f.notice))

export interface YouTubeCaptionRow { language: string; name: string; status: YouTubeItemStatus }
export interface YouTubePlaylistRow { key: string; name: string; status: YouTubeItemStatus }
export interface YouTubeUploadStatuses { captions: YouTubeCaptionRow[]; playlists: YouTubePlaylistRow[]; firstComment: YouTubeItemStatus | null }

const entries = <T>(v: unknown): Partial<T>[] =>
  (Array.isArray(v) ? v.filter((x): x is Partial<T> => !!x && typeof x === 'object') : [])

/** État de chaque piste de sous-titres, de chaque playlist et du premier commentaire ; entrées illisibles écartées. */
export function uploadStatuses(upload: YouTubeUpload | null | undefined): YouTubeUploadStatuses {
  const captions = entries<YouTubeCaption>(upload?.captions).flatMap((c): YouTubeCaptionRow[] => {
    const language = text(c.language)
    return language ? [{ language, name: text(c.name) ?? '', status: captionStatus({ ...c, language }) }] : []
  })
  const playlists = entries<YouTubePlaylistProgress>(upload?.playlists).flatMap((p): YouTubePlaylistRow[] => {
    const id = text(p.id), title = text(p.title)
    return id || title ? [{ key: id ?? `title:${title}`, name: title ?? id ?? '', status: playlistStatus(p) }] : []
  })
  const f = upload?.first_comment
  const firstComment = f && typeof f === 'object' && !Array.isArray(f) ? firstCommentStatus(f) : null
  return { captions, playlists, firstComment }
}

export type YouTubeUploadStep = 'upload' | 'processing' | 'ready' | 'published'
export const YT_UPLOAD_STEPS: readonly YouTubeUploadStep[] = ['upload', 'processing', 'ready', 'published']
/** `{date}` : `publish_at`, mis en forme par l'appelant. */
export const YT_UPLOAD_STEP_TEXT: Record<YouTubeUploadStep, string> = {
  upload: 'Envoi à YouTube…', processing: 'Traitement par YouTube…', ready: 'Prête sur YouTube, sortie le {date}',
  published: 'Publiée sur YouTube',
}

/** Étape d'avancement d'une cible YouTube ; null : rien d'envoyé à l'avance et pas encore partie. */
export function uploadStep(upload: YouTubeUpload | null | undefined, status: string): YouTubeUploadStep | null {
  if (status === 'PUBLISHED') return 'published'
  if (upload?.state === 'processed') return 'ready'
  if (upload?.state === 'sent') return 'processing'
  if (upload?.state === 'uploading' || status === 'DISPATCHING' || status === 'PUBLISHING') return 'upload'
  return null
}

export const studioUrl = (u: Pick<YouTubeUpload, 'studio_url' | 'video_id'> | null | undefined): string | null =>
  u?.studio_url || (u?.video_id ? `https://studio.youtube.com/video/${encodeURIComponent(u.video_id)}/edit` : null)

/** Champ d'une cible : une option de l'API, ou l'heure de sortie. */
export type YouTubeField = 'scheduled_at' | 'format' | 'title' | 'description' | 'tags' | 'category_id' | 'default_language'
  | 'default_audio_language' | 'privacy_status' | 'publish_at' | 'license' | 'embeddable' | 'public_stats_viewable'
  | 'made_for_kids' | 'synthetic_media' | 'recording_date' | 'paid_product_placement' | 'notify_subscribers'
  | 'playlists' | 'first_comment'

// publishAt ne se pose que sur une vidéo jamais publiée ; le premier commentaire part à la sortie.
const FROZEN_AFTER_RELEASE: readonly YouTubeField[] = ['scheduled_at', 'publish_at', 'notify_subscribers', 'first_comment']

const SET_AT_UPLOAD: readonly YouTubeField[] = ['format', 'notify_subscribers']

/** Champ encore modifiable : tout avant l'envoi ; le format et « Prévenir les abonnés » sont des paramètres de l'envoi. */
export function onlineEditable(field: YouTubeField, released: boolean, uploaded: boolean = released): boolean {
  if (uploaded && SET_AT_UPLOAD.includes(field)) return false
  return !(released && FROZEN_AFTER_RELEASE.includes(field))
}

/** Statuts d'une cible déjà partie (ou en train de partir). */
export const DEPARTED: readonly string[] = ['DISPATCHING', 'PUBLISHING', 'ROUTINE_CLAIMED', 'PUBLISHED', 'INBOX']
/** Remplacer la vidéo du post : refusé dès qu'une de ses cibles est partie (l'API répond 409 `already_released`). */
export const canReplaceVideo = (targets: readonly { status: string }[]): boolean => !targets.some(t => DEPARTED.includes(t.status))
