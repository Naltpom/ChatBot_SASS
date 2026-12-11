// Planning, cible YouTube : avancement (sous-titres, playlists et premier commentaire compris), actions proposées selon
// la sortie et ce qu'une modification envoie à PATCH /targets/{id}. Règles communes au site et à l'app :
// core/youtube.ts ; saisie : composer/youtube-options.ts.
import {
  canReplaceVideo, onlineEditable, studioUrl, uploadStatuses, uploadStep, youtubeUpload,
  type YouTubeConfig, type YouTubeField, type YouTubeUpload, type YouTubeUploadStatuses, type YouTubeUploadStep,
} from '../core/youtube.ts'
import { problemsOf, youtubeDefaults, youtubeFromApi, youtubeToApi, type YouTubeOpts } from '../composer/youtube-options.ts'

export interface YouTubeTargetLike { status: string; scheduled_at: string; external_id: string | null; options: Record<string, unknown> }

export interface YouTubeTargetState {
  /** Sortie : publiée sur YouTube. */
  released: boolean
  /** Vidéo déjà reçue par YouTube (envoyée à l'avance, ou sortie). */
  uploaded: boolean
  upload: YouTubeUpload | null
  step: YouTubeUploadStep | null
  studio: string | null
  /** État de chaque piste de sous-titres, de chaque playlist et du premier commentaire. */
  statuses: YouTubeUploadStatuses
}

export function targetState(x: YouTubeTargetLike): YouTubeTargetState {
  const upload = youtubeUpload(x.options)
  const released = x.status === 'PUBLISHED'
  const videoId = upload?.video_id || (released ? x.external_id : null)
  return {
    released, uploaded: released || !!upload?.state || !!upload?.video_id, upload,
    step: uploadStep(upload, x.status), studio: studioUrl({ studio_url: upload?.studio_url, video_id: videoId }),
    statuses: uploadStatuses(upload),
  }
}

export interface YouTubeTargetActions {
  /** Modifier après la sortie (avant : le « Changer l'heure ou le texte » de la carte). */
  editOnline: boolean
  unpublish: boolean
  replace: boolean
  cover: boolean
  captions: boolean
}

export interface ActionsCtx {
  config: YouTubeConfig | null | undefined
  /** Cibles de la publication relue ; null : pas encore relue. */
  postTargets: readonly { status: string }[] | null
  /** Vidéo longue : seule à recevoir une miniature choisie. */
  long: boolean
}

/** Une vidéo sortie ne se modifie que si le serveur l'annonce (chaîne autorisée à modifier ses vidéos). */
export function targetActions(x: YouTubeTargetLike, ctx: ActionsCtx): YouTubeTargetActions {
  const features = ctx.config?.features
  const { released } = targetState(x)
  const before = x.status === 'SCHEDULED'
  const editOnline = released && features?.youtube_edit === true
  return {
    editOnline,
    unpublish: editOnline && x.options.privacy_status !== 'private',
    replace: before && !!ctx.postTargets && canReplaceVideo(ctx.postTargets),
    cover: ctx.long && (before || editOnline),
    captions: features?.youtube_captions === true && (before || released),
  }
}

/** Saisie de départ : une vidéo sortie n'est plus « planifiée », elle est publique. */
export function initialOpts(options: Record<string, unknown>, released: boolean): YouTubeOpts {
  const o = youtubeFromApi(options, youtubeDefaults(null))
  return released && o.visibility === 'scheduled' ? { ...o, visibility: 'public', publishAt: '' } : o
}

const OPT_FIELDS: readonly [keyof YouTubeOpts, YouTubeField][] = [['notify', 'notify_subscribers'], ['firstComment', 'first_comment']]

/** Réglages de la saisie que YouTube ne laisse plus changer. */
export const frozenOpts = (released: boolean, uploaded: boolean): (keyof YouTubeOpts)[] =>
  OPT_FIELDS.filter(([, f]) => !onlineEditable(f, released, uploaded)).map(([k]) => k)

export function withoutFrozen(p: Partial<YouTubeOpts>, frozen: readonly (keyof YouTubeOpts)[]): Partial<YouTubeOpts> {
  return Object.fromEntries(Object.entries(p).filter(([k]) => !frozen.includes(k as keyof YouTubeOpts))) as Partial<YouTubeOpts>
}

/** « Planifiée » sort à l'heure de la cible : `publishAt` la suit. `when` : valeur d'un champ datetime-local. */
export const effectiveOpts = (o: YouTubeOpts, when: string): YouTubeOpts =>
  (o.visibility === 'scheduled' ? { ...o, publishAt: when ? new Date(when).toISOString() : '' } : o)

export interface PatchInput {
  initial: YouTubeOpts; edited: YouTubeOpts
  initialWhen: string; when: string
  released: boolean; uploaded: boolean
}
export type TargetPatch = { scheduled_at?: string; options?: Record<string, unknown> }

/** Corps de PATCH /targets/{id} : seulement les champs changés et encore modifiables (l'API reporte chacun sur
 *  YouTube et garde ce qui a été changé dans YouTube Studio) ; null : rien à envoyer. */
export function targetPatch({ initial, edited, initialWhen, when, released, uploaded }: PatchInput): TargetPatch | null {
  const before = youtubeToApi(effectiveOpts(initial, initialWhen))
  const after = youtubeToApi(effectiveOpts(edited, when))
  const options = Object.fromEntries(Object.entries(after).filter(([k, v]) =>
    onlineEditable(k as YouTubeField, released, uploaded) && JSON.stringify(before[k]) !== JSON.stringify(v)))
  const body: TargetPatch = {}
  if (!released && when && when !== initialWhen) body.scheduled_at = new Date(when).toISOString()
  if (Object.keys(options).length) body.options = options
  return body.scheduled_at || body.options ? body : null
}

/** Saisie refusée, en clés françaises (mêmes contrôles que le composeur, sans la durée : la vidéo est déjà acceptée). */
export const editProblems = (o: YouTubeOpts, when: string, config: YouTubeConfig | null | undefined): string[] =>
  problemsOf(effectiveOpts(o, when), { duration: null, config })
