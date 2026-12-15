// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/youtube-target.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Cible YouTube d'une publication planifiée : avancement de l'envoi (sous-titres, playlists et premier commentaire
// compris), actions proposées selon la sortie de la vidéo et les fonctions annoncées par le serveur, saisie de départ et
// corps de PATCH /targets/{id} réduit aux champs changés encore modifiables.
import {
  canReplaceVideo, fromApi, isLongVideo, longVideosOn, onlineEditable, studioUrl, uploadStatuses, uploadStep, youtubeUpload,
  type YouTubeCaptionRow, type YouTubeConfig, type YouTubeField, type YouTubeItemStatus, type YouTubePlaylistRow,
  type YouTubeUpload, type YouTubeUploadStep, type YouTubeVisibility,
} from '../../../socle/youtube.ts'

export interface YouTubeTargetInput {
  status: string; scheduled_at: string; external_id?: string | null; options: Record<string, unknown> | null | undefined
}
export interface YouTubeTargetCtx {
  /** Cibles de la publication : le remplacement de la vidéo est refusé dès que l'une est partie ; null : pas encore lues. */
  targets: readonly { status: string }[] | null | undefined
  duration: number | null | undefined
  config: YouTubeConfig | null | undefined
  canEdit: boolean
  /** Publication vidéo (miniature et remplacement n'ont de sens que pour elle). */
  video: boolean
}
export interface YouTubeTargetActions { edit: boolean; unpublish: boolean; thumbnail: boolean; replaceVideo: boolean; removeCaptions: boolean }
export interface YouTubeTargetView {
  released: boolean
  /** Vidéo en cours d'envoi ou déjà chez YouTube (envoyée à l'avance ou publiée) : « Prévenir les abonnés » est figé. */
  uploaded: boolean
  upload: YouTubeUpload | null
  /** Vidéo longue : seule à recevoir une miniature choisie. */
  long: boolean
  step: YouTubeUploadStep | null
  /** Date de sortie de l'étape « prête ». */
  releaseAt: string
  studio: string | null
  captions: YouTubeCaptionRow[]
  playlists: YouTubePlaylistRow[]
  firstComment: YouTubeItemStatus | null
  actions: YouTubeTargetActions
}

export function youtubeTargetView(item: YouTubeTargetInput, ctx: YouTubeTargetCtx): YouTubeTargetView {
  const upload = youtubeUpload(item.options)
  const released = item.status === 'PUBLISHED'
  const scheduled = item.status === 'SCHEDULED'
  const features = ctx.config?.features
  const edit = ctx.canEdit && features?.youtube_edit === true
  const long = ctx.video && longVideosOn(ctx.config) && isLongVideo(ctx.duration, ctx.config, fromApi(item.options || {}).format)
  const { captions, playlists, firstComment } = uploadStatuses(upload)
  return {
    released, uploaded: released || !!upload?.state || !!upload?.video_id, upload, long,
    step: uploadStep(upload, item.status),
    releaseAt: upload?.publish_at || item.scheduled_at,
    studio: studioUrl({ studio_url: upload?.studio_url, video_id: upload?.video_id || (released ? item.external_id : null) }),
    captions, playlists, firstComment,
    actions: {
      edit: edit && (scheduled || released),
      unpublish: edit && released && item.options?.privacy_status !== 'private',
      thumbnail: long && ctx.canEdit && (scheduled || (released && edit)),
      replaceVideo: ctx.canEdit && scheduled && ctx.video && !!ctx.targets && canReplaceVideo(ctx.targets),
      removeCaptions: ctx.canEdit && (scheduled || released) && features?.youtube_captions === true,
    },
  }
}

interface ReleaseOpts { visibility: YouTubeVisibility; publishAt: string }

/** Saisie de départ, lue par `parse` (réglages de l'app ou du site). Avant la sortie, une vidéo publique envoyée à
 *  l'avance est « planifiée » à l'heure de la cible ; après, « planifiée » n'existe plus. */
export function youtubeEditStart<O extends ReleaseOpts>(item: YouTubeTargetInput, parse: (options: Record<string, unknown>) => O): O {
  const o = parse(item.options || {})
  if (item.status === 'PUBLISHED') return o.visibility === 'scheduled' ? { ...o, visibility: 'public', publishAt: '' } : o
  const planned = o.visibility === 'scheduled' || (o.visibility === 'public' && !!youtubeUpload(item.options)?.publish_at)
  return planned ? { ...o, visibility: 'scheduled', publishAt: new Date(item.scheduled_at).toISOString() } : o
}

/** Une vidéo planifiée sort à l'heure de la cible (null : heure pas encore saisie). */
export const withRelease = <O extends ReleaseOpts>(y: O, when: Date | null): O =>
  (y.visibility === 'scheduled' ? { ...y, publishAt: when ? when.toISOString() : '' } : y)

/** Saisie refusée, en clés françaises : contrôles `problems` du composeur, sans la durée (la vidéo est déjà acceptée). */
export const youtubeEditProblems = <O extends ReleaseOpts>(y: O, when: Date | null, config: YouTubeConfig | null | undefined,
  problems: (o: O, ctx: { duration: null; config: YouTubeConfig | null | undefined }) => string[]): string[] =>
  problems(withRelease(y, when), { duration: null, config })

/** Nouvelle heure déjà passée (une minute de marge), ou null. */
export const timeProblem = (from: Date, when: Date, now: number): string | null =>
  when.getTime() !== from.getTime() && when.getTime() < now - 60_000 ? "L'heure choisie est déjà passée." : null

interface FrozenOpts { notify: boolean; firstComment: string }
const FROZEN_FIELDS: readonly [keyof FrozenOpts, YouTubeField][] = [['notify', 'notify_subscribers'], ['firstComment', 'first_comment']]

/** Réglages de la saisie que YouTube ne laisse plus changer. */
export const frozenOpts = (released: boolean, uploaded: boolean): (keyof FrozenOpts)[] =>
  FROZEN_FIELDS.filter(([, f]) => !onlineEditable(f, released, uploaded)).map(([k]) => k)

export function withoutFrozen<P extends object>(p: P, frozen: readonly string[]): P {
  return Object.fromEntries(Object.entries(p).filter(([k]) => !frozen.includes(k))) as P
}

export interface YouTubeEditState { released: boolean; uploaded: boolean; from: Date; when: Date | null }
export type YouTubeTargetPatch = { scheduled_at?: string; options?: Record<string, unknown> }

/** Corps de PATCH /targets/{id} : seulement les champs changés et encore modifiables (un champ changé dans YouTube Studio
 *  et pas ici reste tel quel) ; null si rien n'a changé. `toApi` : réglages de l'app ou du site vers l'API. */
export function youtubeTargetPatch<O extends ReleaseOpts>(start: O, next: O, s: YouTubeEditState,
  toApi: (o: O) => Record<string, unknown>): YouTubeTargetPatch | null {
  const before = toApi(withRelease(start, s.from))
  const after = toApi(withRelease(next, s.when))
  const options = Object.fromEntries(Object.entries(after).filter(([k, v]) =>
    onlineEditable(k as YouTubeField, s.released, s.uploaded) && JSON.stringify(v) !== JSON.stringify(before[k])))
  const moved = onlineEditable('scheduled_at', s.released) && !!s.when && s.when.getTime() !== s.from.getTime()
  const changed = Object.keys(options).length > 0
  if (!moved && !changed) return null
  return { ...(moved && s.when ? { scheduled_at: s.when.toISOString() } : {}), ...(changed ? { options } : {}) }
}

/** Réglages de Studio proposés dans la saisie : les playlists restent modifiables après la sortie, le premier commentaire
 *  (posté à la sortie) non. */
export const studioFieldsShown = (config: YouTubeConfig | null | undefined, released: boolean): { playlists: boolean; firstComment: boolean } => {
  const on = config?.features?.youtube_playlists === true
  return { playlists: on, firstComment: on && onlineEditable('first_comment', released) }
}

/** « Dépublier » : la vidéo passe en privée sur YouTube. */
export const UNPUBLISH_PATCH: YouTubeTargetPatch = { options: { privacy_status: 'private' } }
