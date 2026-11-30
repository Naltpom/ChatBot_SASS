// Nature d'une publication (Nouvelle publication) : vidéo, image, texte seul ou carrousel. Logique pure, testée par
// compose-kinds.test.ts. Les plateformes qui acceptent chaque nature viennent de /config (post_kinds) :
// vidéo partout, image et texte sur Threads et Facebook, carrousel sur Threads. Les problèmes sont rendus en codes,
// traduits par l'écran.
import type { PostKind } from './api'

export const KINDS: PostKind[] = ['video', 'image', 'text', 'carousel']
export const KIND_LABEL: Record<PostKind, string> = { video: 'Vidéo', image: 'Image', text: 'Texte', carousel: 'Carrousel' }
type PostKinds = Partial<Record<PostKind, string[]>> | null | undefined

/** Cette plateforme accepte-t-elle cette nature ? Sans `post_kinds` (ancienne API) : la vidéo seulement. */
export function kindAccepts(postKinds: PostKinds, kind: PostKind, platform: string): boolean {
  if (!postKinds) return kind === 'video'
  const list = postKinds[kind]
  return list ? list.includes(platform) : kind === 'video'
}

/** Natures proposées : celles qu'au moins une des plateformes de mes comptes accepte (la vidéo toujours). */
export function availableKinds(postKinds: PostKinds, platforms: string[]): PostKind[] {
  return KINDS.filter(k => k === 'video' || platforms.some(p => kindAccepts(postKinds, k, p)))
}

const ext = (name: string) => (/\.([a-z0-9]+)$/i.exec(name)?.[1] || '').toLowerCase()
export const isImageFile = (f: { type?: string; name: string }) =>
  f.type ? f.type === 'image/jpeg' || f.type === 'image/png' : ['jpg', 'jpeg', 'png'].includes(ext(f.name))
export const isVideoFile = (f: { type?: string; name: string }) =>
  f.type ? f.type === 'video/mp4' || f.type === 'video/quicktime' : ['mp4', 'mov'].includes(ext(f.name))

/** Longueur comptée par Threads : un emoji compte pour sa longueur en UTF-8 (même règle que l'API). */
export function threadsLength(text: string): number {
  let n = 0
  for (const ch of text || '') {
    const c = ch.codePointAt(0) || 0
    n += c > 0xffff || (c >= 0x2600 && c <= 0x27bf) ? new TextEncoder().encode(ch).length : 1
  }
  return n
}

export type MediaProblem = 'need_image' | 'image_type' | 'image_size' | 'carousel_count' | 'carousel_type' | 'carousel_image_size'
export interface MediaLimits { imageMax: number; carouselMax: number; carouselImageMax: number }
type FileLike = { type?: string; name: string; size: number }

/** Problèmes du contenu propre à la nature (la vidéo garde ses règles dans l'écran). */
export function mediaProblems(kind: PostKind, file: FileLike | null, items: FileLike[], limits: MediaLimits): MediaProblem[] {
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

/** Sujet Threads : sans « # », 50 caractères au plus, sans point ni « & ». */
export function topicOk(topic: string): boolean {
  const s = topic.trim().replace(/^#/, '')
  return !s || (s.length <= 50 && !/[.&]/.test(s))
}

/** Lien joint (publication texte) : vide, ou adresse complète en https. */
export const linkOk = (s: string) => !s.trim() || /^https:\/\/[^\s/$.?#][^\s]*$/i.test(s.trim())

/** Format d'une vidéo Facebook : « auto » = Reel de 3 à 90 s, sinon vidéo classique. */
export function facebookFormat(format: 'auto' | 'reel' | 'video', duration: number | null, reelMax = 90): 'reel' | 'video' | null {
  if (format !== 'auto') return format
  if (duration == null) return null
  return duration >= 3 && duration <= reelMax ? 'reel' : 'video'
}
