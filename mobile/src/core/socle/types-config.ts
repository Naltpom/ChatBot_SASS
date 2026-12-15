// FICHIER COPIÉ depuis shared/cm-core/socle/types-config.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { AppsConfig } from './apps.ts'
import type { NetworkFeatures } from './networks.ts'
import type { PostKind } from './platforms.ts'
import type { Metric } from './types-stats.ts'
import type { Platform } from './types.ts'
import type { YouTubeFeatures } from './youtube.ts'


export interface Config {
  tiktok: boolean; youtube: boolean; instagram_api: boolean; max_upload_bytes: number; part_size: number
  tiktok_title_max: number; youtube_title_max: number; youtube_max_duration_sec: number; youtube_daily_posts: number
  /** Vidéo YouTube longue (au-delà de `youtube_max_duration_sec`, celle des Shorts) ; absent : Shorts seulement. */
  youtube_long_max_duration_sec?: number
  instagram_caption_max: number; instagram_max_duration_sec: number; tiktok_stats: boolean
  threads?: boolean; facebook?: boolean; threads_text_max?: number; threads_max_duration_sec?: number
  threads_poll_choices_max?: number; threads_long_text_max?: number; threads_thread_max?: number
  threads_image_max_bytes?: number; threads_carousel_max?: number; facebook_description_max?: number
  // Photos, carrousels et stories Instagram (absents d'une API plus ancienne : replis 8 Mo, 10 éléments, 60 s).
  instagram_image_max_bytes?: number; instagram_carousel_max?: number; instagram_story_max_sec?: number
  facebook_reel_max_sec?: number; facebook_image_max_bytes?: number
  /** Profil LinkedIn (absent : serveur sans LinkedIn, connexion indisponible) et ses limites. */
  linkedin?: boolean; linkedin_text_max?: number; linkedin_max_duration_sec?: number; linkedin_image_max_bytes?: number
  linkedin_carousel_max?: number; linkedin_document_max_bytes?: number
  /** Émissions de podcast (absent : serveur sans la plateforme podcast, connexion indisponible). */
  podcast?: boolean
  /** Nature de publication → plateformes qui l'acceptent. */
  post_kinds?: Partial<Record<PostKind, Platform[]>>
  /** Chiffres relevés par plateforme (miroir de GET /stats → metrics), s'il est donné ; sinon le registre commun. */
  stats_metrics?: Partial<Record<Platform, Metric[]>>
  /** Fonctions ouvertes à la personne connectée ; `flags` : étiquettes des commentaires (docs/CM_FLAGS.md). Absent :
   *  fermé. */
  features?: NetworkFeatures & YouTubeFeatures & {
    flags?: boolean
    /** Références des publications ({url_music}… dans les mots-clés : GET /references, PATCH /posts references). */
    references?: boolean
    /** « Traité MCP » (agent_*) séparé du statut « Traité interface » : champ `agent`, filtre `agent=done|todo`. */
    agent_status?: boolean
    /** Essais Instagram sans limite (Administration → Utilisateurs) : pas de plafond de versions d'essai. */
    ig_trials_unlimited?: boolean
  }
  /** Apps du lanceur ouvertes à la personne ; absent : la maison seule (core/socle/apps.ts). */
  apps?: AppsConfig
}
