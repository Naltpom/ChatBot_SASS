// Nature d'une publication (Nouvelle publication) : vidéo, image, texte seul, carrousel, story, son seul ou document.
// Logique pure, testée par compose-kinds.test.ts. Les plateformes qui acceptent chaque nature viennent de /config
// (post_kinds) : vidéo partout (podcast compris : cm en extrait le son), image sur Instagram, Threads, Facebook et
// LinkedIn, texte sur Threads, Facebook et LinkedIn, carrousel sur Instagram, Threads, Facebook et LinkedIn, story sur
// Instagram et Facebook, son (MP3 ou M4A) sur le podcast seul, document PDF sur LinkedIn seul. Les problèmes
// sont rendus en codes, traduits par l'écran. Sondage, texte long et fil de posts (Threads) : absents de KINDS, proposés
// seulement quand l'écran les passe à availableKinds. Une nature fermée pour la personne vaut [] dans post_kinds : elle
// n'est proposée nulle part (la vidéo ne se ferme jamais).
import type { PostKind } from './api'

export const KINDS: PostKind[] = ['video', 'image', 'text', 'carousel', 'story', 'audio', 'document']
export const KIND_LABEL: Record<PostKind, string> = { video: 'Vidéo', image: 'Image', text: 'Texte', carousel: 'Carrousel', story: 'Story', audio: 'Son',
  poll: 'Sondage', long_text: 'Texte long', thread: 'Fil de posts', document: 'Document' }
type PostKinds = Partial<Record<PostKind, string[]>> | null | undefined

/** Cette plateforme accepte-t-elle cette nature ? Sans `post_kinds` (ancienne API) : la vidéo seulement. */
export function kindAccepts(postKinds: PostKinds, kind: PostKind, platform: string): boolean {
  if (!postKinds) return kind === 'video'
  const list = postKinds[kind]
  return list ? list.includes(platform) : kind === 'video'
}

/** Ce compte peut-il recevoir cette nature ? Instagram géré par la routine : le Reel seulement (photos, carrousels
 *  et stories demandent la connexion officielle). */
export function accountAccepts(postKinds: PostKinds, kind: PostKind, a: { platform: string; mode?: string | null }): boolean {
  if (a.platform === 'instagram' && a.mode === 'routine' && kind !== 'video') return false
  return kindAccepts(postKinds, kind, a.platform)
}

/** Natures proposées : celles qu'au moins un de mes comptes accepte (la vidéo toujours). Une liste de plateformes
 *  (sans mode) suffit aussi. `extra` : natures hors KINDS, ajoutées après elles aux mêmes conditions. */
export function availableKinds(
  postKinds: PostKinds, accounts: (string | { platform: string; mode?: string | null })[], extra: readonly PostKind[] = [],
): PostKind[] {
  const list = accounts.map(a => (typeof a === 'string' ? { platform: a } : a))
  return [...KINDS, ...extra.filter(k => !KINDS.includes(k))]
    .filter(k => k === 'video' || list.some(a => accountAccepts(postKinds, k, a)))
}

const ext = (name: string) => (/\.([a-z0-9]+)$/i.exec(name)?.[1] || '').toLowerCase()
// WebP : accepté par Instagram seulement (converti en JPEG par cm) ; Threads et Facebook le refusent (isWebpFile).
export const isImageFile = (f: { type?: string; name: string }) =>
  f.type ? f.type === 'image/jpeg' || f.type === 'image/png' || f.type === 'image/webp' : ['jpg', 'jpeg', 'png', 'webp'].includes(ext(f.name))
export const isWebpFile = (f: { type?: string; name: string }) => (f.type ? f.type === 'image/webp' : ext(f.name) === 'webp')
export const isVideoFile = (f: { type?: string; name: string }) =>
  f.type ? f.type === 'video/mp4' || f.type === 'video/quicktime' : ['mp4', 'mov'].includes(ext(f.name))
// Son seul : MP3, ou AAC dans un M4A (seuls formats gardés tels quels dans le flux d'un podcast).
const AUDIO_TYPES = ['audio/mpeg', 'audio/mp3', 'audio/mp4', 'audio/x-m4a', 'audio/m4a']
export const isAudioFile = (f: { type?: string; name: string }) => AUDIO_TYPES.includes(f.type || '') || ['mp3', 'm4a'].includes(ext(f.name))
/** Document (LinkedIn) : PDF seulement. */
export const DOCUMENT_ACCEPT = 'application/pdf,.pdf'
export const isPdfFile = (f: { type?: string; name: string }) => (f.type ? f.type === 'application/pdf' : ext(f.name) === 'pdf')
/** Tout fichier son, quel que soit son format. */
const anyAudio = (f: { type?: string; name: string }) => /^audio\//.test(f.type || '') || isAudioFile(f)

export type MediaProblem = 'need_image' | 'image_type' | 'image_size' | 'carousel_count' | 'carousel_type' | 'carousel_image_size'
  | 'need_story' | 'story_type' | 'need_audio' | 'audio_type' | 'audio_kind' | 'need_document' | 'document_type'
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
  if (kind === 'story') {
    // Story : une photo ou une vidéo ; la durée (3 à 60 s) et le poids sont vérifiés par le panneau Instagram.
    if (!file) out.push('need_story')
    else if (!isImageFile(file) && !isVideoFile(file)) out.push('story_type')
  }
  if (kind === 'audio') {
    if (!file) out.push('need_audio')
    else if (!isAudioFile(file)) out.push('audio_type')
  }
  if (kind === 'document') {
    if (!file) out.push('need_document')
    else if (!isPdfFile(file)) out.push('document_type')
  }
  // Un son seul ne part qu'en nature « Son » (podcast) : une vidéo sans image serait refusée par les réseaux.
  if (kind === 'video' && file && anyAudio(file)) out.push('audio_kind')
  return out
}

/** Sujet Threads : sans « # », 50 caractères au plus, sans point ni « & ». */
export function topicOk(topic: string): boolean {
  const s = topic.trim().replace(/^#/, '')
  return !s || (s.length <= 50 && !/[.&]/.test(s))
}

/** Lien joint (publication texte) : vide, ou adresse complète en https. */
export const linkOk = (s: string) => !s.trim() || /^https:\/\/[^\s/$.?#][^\s]*$/i.test(s.trim())

/** Story Instagram : vidéo de 3 à `max` secondes (durée inconnue : pas encore lue, rien à signaler). */
export const storyDurationOk = (duration: number | null, max = 60) => duration == null || (duration >= 3 && duration <= max)

/** Format d'une vidéo Facebook : « auto » = Reel de 3 à 90 s, sinon vidéo classique. */
export function facebookFormat(format: 'auto' | 'reel' | 'video', duration: number | null, reelMax = 90): 'reel' | 'video' | null {
  if (format !== 'auto') return format
  if (duration == null) return null
  return duration >= 3 && duration <= reelMax ? 'reel' : 'video'
}
