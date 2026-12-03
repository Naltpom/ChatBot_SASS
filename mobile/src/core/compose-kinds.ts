// FICHIER COPIÉ depuis shared/cm-core/compose-kinds.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Nature d'une publication (Nouvelle publication du site et de l'app) : vidéo, image, texte seul ou carrousel.
// Les plateformes qui acceptent chaque nature viennent de /config (post_kinds) : vidéo partout, image et texte sur
// Threads et Facebook, carrousel sur Threads ; sans post_kinds (serveur plus ancien), les natures du registre
// (platforms.ts → kinds). Les problèmes du contenu sont rendus en codes (mediaProblems), mis en phrases par
// mediaProblemText avec le `t` de l'écran. Aussi : limites d'image et de carrousel, sujet et lien Threads, format
// d'une vidéo Facebook. Logique pure, testée par compose-kinds.test.ts.
import type { Config } from './api-app.ts'
import type { Translate } from './i18n.ts'
import { PLATFORM_IDS, PLATFORM_LABEL, POST_KINDS, isPlatform, platformsWhere, type Platform, type PostKind } from './platforms.ts'

/** Champs de /config lus par la Nouvelle publication (règles de composer.ts et compose-flow.ts). */
export type ComposeConfig = Pick<Config, 'max_upload_bytes' | 'part_size' | 'youtube_max_duration_sec' | 'instagram_max_duration_sec'
  | 'threads_text_max' | 'threads_max_duration_sec' | 'threads_image_max_bytes' | 'threads_carousel_max'
  | 'facebook_description_max' | 'facebook_reel_max_sec' | 'facebook_image_max_bytes' | 'post_kinds' | 'features'>

export const MB = 1024 * 1024
/** Natures, dans l'ordre affiché (POST_KINDS du registre). */
export const KINDS: readonly PostKind[] = POST_KINDS
/** Libellé d'une nature (clé française, traduite par l'écran). */
export const KIND_LABEL: Record<PostKind, string> = { video: 'Vidéo', image: 'Image', text: 'Texte', carousel: 'Carrousel' }
type PostKinds = Partial<Record<PostKind, readonly string[]>> | null | undefined

/** Cette plateforme accepte-t-elle cette nature ? Sans `post_kinds` (serveur plus ancien) : les natures du registre
 *  partagé, qui sont celles que le serveur annonce aujourd'hui (routers/cm.py envoie toujours post_kinds). */
export function kindAccepts(postKinds: PostKinds, kind: PostKind, platform: string): boolean {
  const list: readonly string[] = postKinds?.[kind] ?? platformsWhere(d => d.kinds.includes(kind))
  return list.includes(platform)
}

/** Natures proposées : celles qu'au moins une de ces plateformes accepte (la vidéo toujours). */
export function availableKinds(postKinds: PostKinds, platforms: readonly string[]): PostKind[] {
  return KINDS.filter(k => k === 'video' || platforms.some(p => kindAccepts(postKinds, k, p)))
}

/** Compte où l'on peut publier : en service et pas en lecture seule. */
export const canPublish = (a: { can_publish?: boolean | null; role?: string | null }) => !!a.can_publish && a.role !== 'viewer'

/** Natures proposées d'après les comptes : seuls comptent ceux où l'on peut publier (un compte en lecture seule ou à
 *  reconnecter ne fait pas proposer une nature qu'on ne pourrait envoyer nulle part). */
export function offeredKinds(postKinds: PostKinds, accounts: readonly { platform: string; can_publish?: boolean | null; role?: string | null }[]): PostKind[] {
  return availableKinds(postKinds, [...new Set(accounts.filter(canPublish).map(a => a.platform))])
}

/** Pourquoi ce compte ne peut pas recevoir cette nature (phrase traduite), ou null. */
export function kindProblem(postKinds: PostKinds, kind: PostKind, platform: string, t: Translate): string | null {
  if (kindAccepts(postKinds, kind, platform)) return null
  return t('Pas de « {kind} » sur {platform}', { kind: t(KIND_LABEL[kind]), platform: isPlatform(platform) ? PLATFORM_LABEL[platform] : platform })
}

// ——— Limites des natures image et carrousel ———

export interface MediaLimits { imageMax: number; carouselMax: number; carouselImageMax: number }

/** Limites qu'impose une plateforme (Threads : image de 8 Mo, carrousel de 20 éléments ; Facebook : image de 10 Mo). */
export function platformLimits(p: Platform, config: ComposeConfig | null | undefined): Partial<MediaLimits> {
  if (p === 'threads') {
    const img = config?.threads_image_max_bytes || 8 * MB
    return { imageMax: img, carouselMax: config?.threads_carousel_max || 20, carouselImageMax: img }
  }
  if (p === 'facebook') return { imageMax: config?.facebook_image_max_bytes || 10 * MB }
  return {}
}

/** Limites du contenu avant le choix des comptes : la plus large des plateformes (chaque compte vérifie ensuite la
 *  sienne). */
export function mediaLimits(config: ComposeConfig | null | undefined): MediaLimits {
  const most = (f: keyof MediaLimits) => Math.max(0, ...PLATFORM_IDS.map(p => platformLimits(p, config)[f] ?? 0))
  return { imageMax: most('imageMax'), carouselMax: most('carouselMax'), carouselImageMax: most('carouselImageMax') }
}

/** Nombre d'éléments d'un carrousel : de 2 au plafond de /config (20). */
export const carouselRange = (config: ComposeConfig | null | undefined): [number, number] => [2, mediaLimits(config).carouselMax]

// ——— Contenu choisi ———

/** Fichier vu par ces règles : type mime (absent : on lit l'extension du nom), nom, taille. Le site passe un File,
 *  l'app ce que la galerie donne. */
export interface FileLike { type?: string | null; name: string; size: number }

const ext = (name: string) => (/\.([a-z0-9]+)$/i.exec(name)?.[1] || '').toLowerCase()
export const isImageFile = (f: Pick<FileLike, 'type' | 'name'>) =>
  f.type ? f.type === 'image/jpeg' || f.type === 'image/png' : ['jpg', 'jpeg', 'png'].includes(ext(f.name))
export const isVideoFile = (f: Pick<FileLike, 'type' | 'name'>) =>
  f.type ? f.type === 'video/mp4' || f.type === 'video/quicktime' : ['mp4', 'mov'].includes(ext(f.name))

export type MediaProblem = 'need_image' | 'image_type' | 'image_size' | 'carousel_count' | 'carousel_type' | 'carousel_image_size'

/** Problèmes du contenu propre à la nature (la vidéo : « Choisissez une vidéo », dans compose-flow.ts). */
export function mediaProblems(kind: PostKind, file: FileLike | null | undefined, items: readonly FileLike[], limits: MediaLimits): MediaProblem[] {
  const out: MediaProblem[] = []
  if (kind === 'image') {
    if (!file) out.push('need_image')
    else if (!isImageFile(file)) out.push('image_type')
    else if (file.size > limits.imageMax) out.push('image_size')
  }
  if (kind === 'carousel') {
    if (items.length < 2 || items.length > limits.carouselMax) out.push('carousel_count')
    if (items.some(f => !isImageFile(f) && !isVideoFile(f))) out.push('carousel_type')
    else if (items.some(f => isImageFile(f) && f.size > limits.carouselImageMax)) out.push('carousel_image_size')
  }
  return out
}

/** Problème du contenu → phrase. */
export function mediaProblemText(m: MediaProblem, l: MediaLimits, t: Translate, fmtSize: (bytes: number) => string): string {
  if (m === 'need_image') return t('Choisissez une image.')
  if (m === 'image_type') return t('Image JPEG ou PNG seulement.')
  if (m === 'image_size') return t('Image trop lourde ({max} au plus).', { max: fmtSize(l.imageMax) })
  if (m === 'carousel_count') return t('Un carrousel compte de 2 à {max} images ou vidéos.', { max: l.carouselMax })
  if (m === 'carousel_type') return t('Carrousel : images JPEG ou PNG et vidéos MP4 ou MOV seulement.')
  return t('Carrousel : chaque image fait {max} au plus.', { max: fmtSize(l.carouselImageMax) })
}

// ——— Petites règles des réseaux ———

/** Sujet Threads : sans « # », 50 caractères au plus, sans point ni « & » (même règle que l'API). */
export function topicOk(topic: string): boolean {
  const s = topic.trim().replace(/^#/, '')
  return !s || (s.length <= 50 && !/[.&]/.test(s))
}

/** Lien joint (publication texte) : vide, ou adresse complète en https (motif de l'API, base.py `_link`, limité au
 *  https que les écrans annoncent). */
export const linkOk = (s: string) => !s.trim() || /^https:\/\/[^\s/$.?#][^\s]*$/i.test(s.trim())

/** Format d'une vidéo Facebook : « auto » = Reel de 3 à 90 s, sinon vidéo classique ; null : durée inconnue. */
export function facebookFormat(format: 'auto' | 'reel' | 'video', duration: number | null, reelMax = 90): 'reel' | 'video' | null {
  if (format !== 'auto') return format
  if (duration == null) return null
  return duration >= 3 && duration <= reelMax ? 'reel' : 'video'
}
