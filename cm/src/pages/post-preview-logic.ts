// Fiche Publication : miniatures d'une vidéo, diapos d'un carrousel et ce que chaque diapo montre, cibles d'un
// brouillon (celles qui attendent d'être programmées, celles déjà parties gardent leur carte), mention « Média
// supprimé ».
import type { CalendarItem, Post } from '../api'
import { isReuploadable, mediaBlocked, mediaRemovedState, type MediaRemovedState, type PostMediaItem, type PostPreviewImage } from '../core/post-preview.ts'
import type { LightboxSlide } from './PostLightbox'

/** Miniatures d'une vidéo, essayées dans l'ordre : celle du serveur, celle gardée en base, puis celle de la
 *  bibliothèque (vidéo de la bibliothèque sans couverture). Vides et doublons retirés. */
export function videoPosterSources(x: { thumbnail: string; preview?: PostPreviewImage | null; assetThumbnail?: string | null }): string[] {
  const list = [x.thumbnail, x.preview?.url, x.assetThumbnail].filter((s): s is string => !!s)
  return [...new Set(list)]
}

/** Diapos dans l'ordre de leur `index` ; sans la liste (API qui ne la rend pas) : une seule image, la miniature en
 *  base, sinon celle du serveur. */
export function carouselSlides(x: {
  items?: readonly PostMediaItem[] | null; preview?: PostPreviewImage | null
  itemPath: (index: number) => string; thumbnail: string; alt: string
}): LightboxSlide[] {
  const items = x.items ?? []
  if (!items.length) return [{ src: x.preview?.url ?? x.thumbnail, mime: 'image/jpeg', alt: x.alt }]
  return [...items].sort((a, b) => a.index - b.index)
    .map(i => ({ src: i.available ? x.itemPath(i.index) : null, mime: i.mime, alt: x.alt }))
}

export type SlideView =
  | { look: 'image' }
  | { look: 'video' }
  /** Miniature en base à la place de la diapo ; `lost` : son fichier est perdu (mention en pastille). */
  | { look: 'still'; src: string; lost: boolean }
  | { look: 'video-icon' }
  | { look: 'missing' }

/** Ce qu'une diapo montre. Seule la diapo visible monte son lecteur vidéo : chaque lecteur relit le fichier, depuis
 *  le Drive quand le serveur ne l'a plus. Ailleurs, la première diapo prend la miniature en base, les autres une
 *  icône. Première diapo perdue : la miniature en base, avec la mention. */
export function slideView(slide: LightboxSlide, index: number, visible: number, preview: string | null): SlideView {
  const still = index === 0 ? preview : null
  if (!slide.src) return still ? { look: 'still', src: still, lost: true } : { look: 'missing' }
  if (!(slide.mime || '').startsWith('video/')) return { look: 'image' }
  if (index === visible) return { look: 'video' }
  return still ? { look: 'still', src: still, lost: false } : { look: 'video-icon' }
}

/** Comptes d'un brouillon qui attendent d'être programmés. */
export const draftTargets = (post: Pick<Post, 'targets'>) => post.targets.filter(x => x.status === 'DRAFT')

/** Cibles d'un brouillon déjà parties (mise de côté d'une partie des comptes seulement), en cartes de plateformes
 *  comme dans le planning ; les annulées n'en ont pas. */
export function heldTargetCards(post: Pick<Post, 'targets' | 'kind' | 'item_count'>, title: string): CalendarItem[] {
  return post.targets.filter(x => x.status !== 'DRAFT' && x.status !== 'CANCELLED').map(x => ({
    ...x, kind: 'target' as const, at: x.published_at || x.scheduled_at, title,
    post_kind: post.kind ?? null, item_count: post.item_count ?? null,
  }))
}

export interface RemovedView extends MediaRemovedState {
  /** Redépôt proposé (PUT /posts/{id}/video) : seulement pour une vidéo, et à qui peut modifier la publication. */
  canReupload: boolean
}

/** Mention « Média supprimé » de la fiche ; null si le fichier est là. Le serveur ne reprend qu'une vidéo : une
 *  image, une story ou un carrousel montre le motif « recréez la publication » sans redépôt. */
export function removedView(post: Pick<Post, 'media_removed' | 'blocked_reason' | 'kind'>, canEdit: boolean): RemovedView | null {
  const r = mediaRemovedState(post)
  return r && { ...r, canReupload: canEdit && isReuploadable(post.kind) }
}

/** Motif qui grise « Publier maintenant » et « Relancer » d'une carte : la publication relue si on l'a, sinon la
 *  cible du planning (`media_removed` et `post_kind` de GET /calendar). */
export function cardBlocked(item: { media_removed?: Post['media_removed']; post_kind?: string | null },
  post?: Pick<Post, 'media_removed' | 'blocked_reason' | 'kind'> | null): string | null {
  return mediaBlocked(post ?? { media_removed: item.media_removed ?? null, kind: item.post_kind }, 'retry')
}
