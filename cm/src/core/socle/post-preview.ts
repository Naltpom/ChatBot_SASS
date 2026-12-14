// FICHIER COPIÉ depuis shared/cm-core/socle/post-preview.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Aperçu et téléchargement d'une publication (fiche Publication et fiche Brouillon) : mise en page par nature, ratio
// du cadre, textes à montrer (sondage, texte long, fil), fichiers à télécharger et retour du téléchargement.
// Pur : chaque projet affiche, appelle ses propres fonctions d'API et passe les clés françaises rendues ici à son `t`
// (POST_PREVIEW_TEXTS les liste toutes, pour les tests de traduction des projets).
//
// Champs lus sur la publication (GET /api/cm/posts/{id}, listes de brouillons et de publications) ; un champ absent
// vient d'un serveur plus ancien : son repli est indiqué à chaque champ.
import type { PostKind } from './platforms.ts'
import type { MediaRemoved } from './types.ts'

/** Élément d'un carrousel (`items` de GET /posts/{id}) ; `index` part de 0, `available` : fichier encore lisible sur
 *  le serveur ou dans le Drive. */
export interface PostMediaItem { index: number; mime: string | null; duration_sec: number | null; available: boolean }
/** Miniature gardée en base (`preview`) ; ses dimensions ont le ratio du média. */
export interface PostPreviewImage { url: string; width: number; height: number }

export interface PreviewTarget { status: string; options?: Record<string, unknown> | null }
export interface PreviewPost {
  id: number
  /** Absent : vidéo (valeur par défaut de l'API). */
  kind?: PostKind | string | null
  status?: string | null
  caption?: string | null
  has_media?: boolean | null
  has_cover?: boolean | null
  /** Vidéo de la bibliothèque : relue depuis le Drive au téléchargement. */
  asset_id?: number | null
  /** `video_id` : fichier principal archivé dans le Drive. */
  archive?: { video_id?: string | null } | null
  /** Fichier principal lisible (serveur ou Drive). Absent : serveur plus ancien, repli sur has_media, asset_id et archive. */
  media_available?: boolean | null
  /** Type du fichier principal. Absent : serveur plus ancien, repli sur la nature. */
  mime_type?: string | null
  /** Absent : serveur plus ancien, repli : aucune diapo téléchargeable. */
  items?: readonly PostMediaItem[] | null
  item_count?: number | null
  /** Absent : serveur plus ancien, repli : cadre mesuré sur le média chargé. */
  preview?: PostPreviewImage | null
  draft_at?: string | null
  /** Fichier retiré du stockage : couverture, légende et chiffres restent, rien ne peut relire le média. */
  media_removed?: MediaRemoved | null
  /** Actions qui relisent le média, permises par le serveur. Absent : serveur plus ancien, permis. */
  can_retry?: boolean | null
  can_add_targets?: boolean | null
  can_download?: boolean | null
  /** Pourquoi une action ci-dessus est refusée ('media_removed'). */
  blocked_reason?: string | null
  targets: readonly PreviewTarget[]
}

// --- mise en page ---
export type PreviewLayout = 'video' | 'image' | 'carousel' | 'text' | 'long_text' | 'thread' | 'poll' | 'audio' | 'generic'
const FIXED_LAYOUT: Readonly<Record<string, PreviewLayout>> = {
  video: 'video', image: 'image', carousel: 'carousel', text: 'text', long_text: 'long_text', thread: 'thread',
  poll: 'poll', audio: 'audio',
}
const TEXT_LAYOUTS: readonly PreviewLayout[] = ['text', 'long_text', 'thread', 'poll']

/** Mise en page de l'aperçu. Une story est une photo ou une vidéo selon son fichier. Une nature que ce code ne
 *  connaît pas encore (ajoutée par l'API dans `post_kinds`) : aperçu générique avec son fichier, sinon son texte. */
export function previewLayout(kind: string | null | undefined, x: { hasMedia: boolean; mime?: string | null; itemCount?: number | null }): PreviewLayout {
  const k = kind || 'video'
  if (k === 'story') return (x.mime || '').startsWith('video/') ? 'video' : 'image'
  const fixed = FIXED_LAYOUT[k]
  if (fixed) return fixed
  return x.hasMedia || (x.itemCount ?? 0) > 0 ? 'generic' : 'text'
}
export const isTextLayout = (l: PreviewLayout): boolean => TEXT_LAYOUTS.includes(l)

// --- ratio du cadre ---
/** Plus haut qu'une vidéo verticale, ou plus large qu'un lien partagé : le cadre s'arrête là, bandes neutres autour. */
export const PREVIEW_RATIO_MIN = 9 / 16
export const PREVIEW_RATIO_MAX = 1.91
const DEFAULT_RATIO: Readonly<Partial<Record<PreviewLayout, number>>> = { video: 9 / 16, image: 1, carousel: 1, audio: 1, generic: 1 }
type Size = { width: number; height: number }
const ratioOf = (s: Size | null | undefined): number | null =>
  s && Number.isFinite(s.width) && Number.isFinite(s.height) && s.width > 0 && s.height > 0 ? s.width / s.height : null

/** Ratio largeur / hauteur du cadre : miniature en base (connue dès l'ouverture, pas de saut de mise en page), sinon
 *  mesure du média chargé, sinon défaut de la nature ; borné. null : nature sans média (texte, sondage…). */
export function previewRatio(layout: PreviewLayout, x: { preview?: Size | null; measured?: Size | null } = {}): number | null {
  if (isTextLayout(layout)) return null
  const r = ratioOf(x.preview) ?? ratioOf(x.measured) ?? DEFAULT_RATIO[layout] ?? 1
  return Math.min(PREVIEW_RATIO_MAX, Math.max(PREVIEW_RATIO_MIN, r))
}

// --- textes ---
export interface PreviewTexts {
  /** Texte du post (question du sondage, premier post du fil, texte au-dessus du texte long). */
  text: string | null
  choices: string[]
  longText: string | null
  /** Suites du fil, dans l'ordre. */
  thread: string[]
}
const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null)
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((s): s is string => typeof s === 'string' && s.trim() !== '') : [])
const TEXT_OPTIONS = ['text', 'caption', 'description', 'title'] as const

/** Textes de l'aperçu. Choix du sondage, texte long et suites du fil ne vivent que dans les options de la cible qui
 *  les porte (Threads) : son texte est alors celui du post (la question du sondage). */
export function previewTexts(post: Pick<PreviewPost, 'caption' | 'targets'>): PreviewTexts {
  const live = post.targets.filter(t => t.status !== 'CANCELLED')
  const carrier = [...live, ...post.targets].find(t => ['poll_choices', 'long_text', 'thread'].some(k => t.options?.[k] != null))
  const o = carrier?.options ?? {}
  const fromTargets = live.flatMap(t => TEXT_OPTIONS.map(k => str(t.options?.[k]))).find(Boolean) ?? null
  return {
    text: str(o.text) ?? str(post.caption) ?? fromTargets,
    choices: strs(o.poll_choices),
    longText: str(o.long_text),
    thread: strs(o.thread),
  }
}

// --- brouillon ---
/** Brouillon comme le serveur l'entend (seul cas où « Programmer » est accepté) : mis de côté (`draft_at`) et fichier
 *  reçu (READY). Une publication encore en réception a des cibles DRAFT sans être un brouillon ; un brouillon
 *  partiel garde aussi des cibles programmées ou publiées. */
export function isDraftPost(post: Pick<PreviewPost, 'draft_at' | 'status'>): boolean {
  return post.draft_at != null && post.status === 'READY'
}

// --- média supprimé ---
const REMOVED = {
  label: 'Média supprimé',
  rotation: 'Le fichier a été retiré du stockage pour faire de la place. Couverture, légende, statistiques et liens restent.',
  retention: 'Le fichier a été retiré du stockage à la fin de la durée de conservation choisie. Couverture, légende, statistiques et liens restent.',
  other: 'Le fichier n’est plus disponible. Couverture, légende, statistiques et liens restent.',
  blockedVideo: 'Média supprimé : redéposez la vidéo pour la réutiliser.',
  blockedOther: 'Média supprimé : recréez la publication pour la réutiliser.',
  reupload: 'Redéposer le fichier',
} as const

/** Seule une vidéo se redépose (PUT /posts/{id}/video) ; nature absente : vidéo, valeur par défaut de l'API. */
export const isReuploadable = (kind: PreviewPost['kind']): boolean => (kind ?? 'video') === 'video'

/** Motif d'une action grisée parce que le média a été retiré (clé française), même texte que l'API : redépôt pour
 *  une vidéo, nouvelle publication pour le reste (image, story, carrousel, son). */
export const mediaRemovedBlocked = (kind: PreviewPost['kind']): string =>
  isReuploadable(kind) ? REMOVED.blockedVideo : REMOVED.blockedOther

/** Le fichier a été retiré du stockage : annoncé par `media_removed`, ou par le refus du serveur. */
export const isMediaRemoved = (post: Pick<PreviewPost, 'media_removed' | 'blocked_reason'>): boolean =>
  post.media_removed != null || post.blocked_reason === 'media_removed'

/** Actions qui relisent le média : Relancer / Réessayer, Ajouter une plateforme, Télécharger le fichier, Publier
 *  maintenant. */
export type MediaAction = 'retry' | 'addTargets' | 'download' | 'publishNow'
export interface MediaRemovedState {
  /** Date ISO du retrait (null : refus du serveur sans date). */
  at: string | null
  label: string
  detail: string
  /** Libellé du lien vers le redépôt d'une vidéo (PUT /posts/{id}/video). */
  reupload: string
  /** Motif à montrer sur chaque action grisée. */
  blocked: Readonly<Record<MediaAction, string>>
}

type RemovedPost = Pick<PreviewPost, 'media_removed' | 'blocked_reason'> & Partial<Pick<PreviewPost, 'kind'>>

/** Mention « Média supprimé » d'une publication (fiche, carte du planning) ; null si son fichier est là. */
export function mediaRemovedState(post: RemovedPost): MediaRemovedState | null {
  if (!isMediaRemoved(post)) return null
  const r = post.media_removed
  const blocked = mediaRemovedBlocked(post.kind)
  const detail = !r || r.reason === 'rotation' ? REMOVED.rotation : r.reason === 'retention' ? REMOVED.retention : REMOVED.other
  return {
    at: r?.at ?? null, label: REMOVED.label, detail,
    reupload: REMOVED.reupload,
    blocked: { retry: blocked, addTargets: blocked, download: blocked, publishNow: blocked },
  }
}

/** Motif qui grise une action à cause du média retiré, null si le média n'empêche rien. Les autres refus (statut,
 *  droits) restent l'affaire de l'écran. */
export function mediaBlocked(post: RemovedPost, action: MediaAction): string | null {
  return mediaRemovedState(post)?.blocked[action] ?? null
}

/** Tous les textes (clés françaises) de « Média supprimé ». */
export const MEDIA_REMOVED_TEXTS: readonly string[] = Object.values(REMOVED)

// --- téléchargement ---
/** `media` : fichier principal (download-link?kind=video, quelle que soit la nature) ; `thumbnail` : miniature
 *  (kind=thumbnail, ou `preview.url` quand `source` vaut 'preview') ; `item` : diapo `index` (kind=item&index=…).
 *  `name` : nom proposé ; pour la miniature, l'extension rendue par le serveur prime si elle diffère. `mime` : type
 *  connu, ou déduit de la nature quand l'API ne le donne pas (null : inconnu). */
export interface DownloadFile { what: 'media' | 'thumbnail' | 'item'; index?: number; name: string; mime: string | null; source?: 'preview' }
/** `files` vide : rien à télécharger. `reason` (clé de texte) : bouton désactivé avec ce motif ; null : pas de bouton
 *  (nature sans fichier). `notice` : à dire dans le retour (vidéo sans miniature). */
export interface DownloadPlan { files: DownloadFile[]; reason: string | null; notice: string | null }

const TEXT = {
  missing: 'Fichier original indisponible',
  receiving: 'Fichier en cours d’envoi',
  noThumbnail: 'Vidéo seule : pas de miniature',
  progress: 'Téléchargement {current}/{total}',
  savedOne: '1 fichier enregistré',
  savedMany: '{n} fichiers enregistrés',
  failedOne: '1 fichier non enregistré',
  failedMany: '{n} fichiers non enregistrés',
  retry: 'Réessayer',
  download: 'Télécharger',
  videoAndThumb: 'Télécharger la vidéo et sa miniature',
  video: 'Télécharger la vidéo',
  image: 'Télécharger l’image',
  audio: 'Télécharger le son',
  file: 'Télécharger le fichier',
  itemOne: 'Télécharger l’élément du carrousel',
  itemMany: 'Télécharger les {n} éléments du carrousel',
} as const

const EXT: Readonly<Record<string, string>> = {
  'video/mp4': 'mp4', 'video/quicktime': 'mov', 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp',
  'image/gif': 'gif', 'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/x-m4a': 'm4a', 'audio/mp4': 'm4a', 'audio/aac': 'm4a',
}
const FAMILY_EXT: Readonly<Record<string, string>> = { video: 'mp4', image: 'jpg', audio: 'mp3' }
const LAYOUT_MIME: Readonly<Partial<Record<PreviewLayout, string>>> = { video: 'video/mp4', image: 'image/jpeg', audio: 'audio/mpeg' }
const extOf = (mime: string | null): string => (mime ? EXT[mime] ?? FAMILY_EXT[mime.split('/')[0]] ?? 'bin' : 'bin')

/** Fichier principal lisible : annoncé par l'API, sinon sur le serveur, dans la bibliothèque ou archivé. */
export function mediaAvailable(post: Pick<PreviewPost, 'status' | 'media_available' | 'has_media' | 'asset_id' | 'archive' | 'media_removed' | 'blocked_reason'>): boolean {
  if (post.status && post.status !== 'READY') return false
  if (isMediaRemoved(post)) return false
  if (post.media_available != null) return post.media_available
  return Boolean(post.has_media || post.asset_id != null || post.archive?.video_id)
}

/** Fichiers lancés par l'unique bouton Télécharger, dans l'ordre. `thumbnail` : la miniature ordinaire existe
 *  (couverture, image de la vidéo ou de la plateforme ; false quand son chargement a échoué) ; sans elle, la miniature
 *  en base la remplace, sans jamais remplacer le fichier principal. */
export function downloadPlan(post: PreviewPost, x: { thumbnail?: boolean } = {}): DownloadPlan {
  const hasMedia = mediaAvailable(post)
  const items = post.items ?? []
  const layout = previewLayout(post.kind, { hasMedia, mime: post.mime_type, itemCount: post.item_count ?? items.length })
  const none: DownloadPlan = { files: [], reason: null, notice: null }
  if (isTextLayout(layout)) return none
  if (isMediaRemoved(post)) return { files: [], reason: mediaRemovedBlocked(post.kind), notice: null }
  const unavailable: DownloadPlan = { files: [], reason: post.status === 'RECEIVING' ? TEXT.receiving : TEXT.missing, notice: null }
  const base = `cm-${post.id}`
  if (layout === 'carousel') {
    const files = items.filter(i => i.available).sort((a, b) => a.index - b.index).map((i): DownloadFile =>
      ({ what: 'item', index: i.index, name: `${base}-${String(i.index + 1).padStart(2, '0')}.${extOf(i.mime ?? 'image/jpeg')}`, mime: i.mime }))
    return files.length ? { files, reason: null, notice: null } : unavailable
  }
  if (!hasMedia) return unavailable
  const mime = post.mime_type || LAYOUT_MIME[layout] || null
  const media: DownloadFile = { what: 'media', name: `${base}.${extOf(mime)}`, mime }
  if (layout !== 'video' || post.kind === 'story') return { files: [media], reason: null, notice: null }
  if (post.has_cover || x.thumbnail !== false) return { files: [media, { what: 'thumbnail', name: `${base}-miniature.jpg`, mime: null }], reason: null, notice: null }
  if (post.preview) return { files: [media, { what: 'thumbnail', name: `${base}-miniature.webp`, mime: 'image/webp', source: 'preview' }], reason: null, notice: null }
  return { files: [media], reason: null, notice: TEXT.noThumbnail }
}

export interface TextRef { key: string; params?: Record<string, number> }

/** Libellé accessible du bouton Télécharger, d'après ce qu'il lance. */
export function downloadLabel(plan: DownloadPlan): TextRef {
  const items = plan.files.filter(f => f.what === 'item').length
  if (items) return items === 1 ? { key: TEXT.itemOne } : { key: TEXT.itemMany, params: { n: items } }
  const media = plan.files.find(f => f.what === 'media')
  if (!media) return { key: TEXT.download }
  if (plan.files.some(f => f.what === 'thumbnail')) return { key: TEXT.videoAndThumb }
  const family = (media.mime || '').split('/')[0]
  if (family === 'video') return { key: TEXT.video }
  if (family === 'image') return { key: TEXT.image }
  if (family === 'audio') return { key: TEXT.audio }
  return { key: TEXT.file }
}

/** Retour dans l'écran : en cours (fichier en cours sur le total), tout enregistré, ou des échecs (« Réessayer » ne
 *  relance que les fichiers manquants). */
export function downloadStatus(done: number, total: number, failed: number): TextRef & { state: 'progress' | 'done' | 'failed' } {
  if (done + failed < total) return { state: 'progress', key: TEXT.progress, params: { current: done + failed + 1, total } }
  if (failed > 0) return failed === 1 ? { state: 'failed', key: TEXT.failedOne } : { state: 'failed', key: TEXT.failedMany, params: { n: failed } }
  return done === 1 ? { state: 'done', key: TEXT.savedOne } : { state: 'done', key: TEXT.savedMany, params: { n: done } }
}

/** Tous les textes (clés françaises) de ce module, hors « Média supprimé » (MEDIA_REMOVED_TEXTS). */
export const POST_PREVIEW_TEXTS: readonly string[] = Object.values(TEXT)
