// FICHIER COPIÉ depuis shared/cm-core/socle/types-posts.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { Forecast } from './forecast.ts'
import type { PostKind } from './platforms.ts'
import type { PostMediaItem, PostPreviewImage } from './post-preview.ts'
import type { Rights, TargetStatus } from './types-accounts.ts'
import type { Video } from './types-library.ts'
import type { CalendarDay } from './types-stats.ts'
import type { MediaRemoved, Platform } from './types.ts'

export interface Target {
  id: number; post_id: number; platform: Platform; account_id: number; account_name: string | null
  scheduled_at: string; options: Record<string, unknown>; status: TargetStatus; external_id: string | null
  url: string | null; fail_reason: string | null; error_message: string | null; notice: string | null
  published_at: string | null; can_edit: boolean; can_retry: boolean; can_cancel?: boolean; is_draft?: boolean
  /** PATCH /targets/{id} accepté (pas encore partie, ou publiée sur une plateforme modifiable en ligne). */
  can_modify?: boolean
  /** À publier à la main : publication programmée coupée pour la plateforme (Administration → Diffusion). */
  is_manual?: boolean
}

export interface Post {
  id: number; org_id?: number | null; title: string; caption: string | null; file_name: string | null; video_size: number
  duration_sec: number | null; status: string; has_media: boolean; created_at: string; targets: Target[]
  rights?: Rights | null; rights_note?: string | null; rights_warning?: string | null
  kind?: PostKind; item_count?: number | null
  /** Brouillon : mis de côté le … (null : publication ordinaire). */
  draft_at?: string | null
  /** GET /posts/{id} : cibles sur des comptes que cette personne ne voit pas (tiroir partagé). */
  hidden_targets?: number
  /** Valeurs des références de la publication ({clé: valeur}), citées par les mots-clés ({url_music}). */
  references?: Record<string, string>
  /** Version d'essai Instagram : la publication principale (ses références valent pour celle-ci tant qu'elle n'a pas
   *  les siennes). */
  variant_of?: number | null
  has_cover?: boolean
  /** Vidéo de la bibliothèque ; `archive.video_id` : fichier principal archivé dans le Drive. */
  asset_id?: number | null; archive?: { video_id?: string | null } | null
  /** Fichier principal : type, et lisible sur le serveur, dans la bibliothèque ou dans le Drive. Diapos d'un carrousel
   *  (`items`) et miniature gardée en base (`preview`). Absents si l'API ne les rend pas : replis de core/post-preview.ts. */
  mime_type?: string | null; media_available?: boolean; items?: PostMediaItem[]; preview?: PostPreviewImage | null
  /** Fichier retiré du stockage et actions qui relisent le média (core/socle/post-preview.ts, mediaRemovedState). */
  media_removed?: MediaRemoved | null; can_retry?: boolean | null; can_add_targets?: boolean | null; can_download?: boolean | null
  blocked_reason?: string | null
}

export type CalendarItem =
  | (Video & { kind: 'video'; at: string; group?: string; post_kind?: PostKind | null; item_count?: number | null; forecast?: Forecast | null })
  | (Target & { kind: 'target'; at: string; title: string; group?: string; rights?: Rights | null; variant_of?: number | null
      post_kind?: PostKind | null; item_count?: number | null; forecast?: Forecast | null; media_removed?: MediaRemoved | null })

export interface Calendar { start: string; end: string; items: CalendarItem[]; days: CalendarDay[] }
