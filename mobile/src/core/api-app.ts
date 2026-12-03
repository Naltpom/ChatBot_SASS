// FICHIER COPIÉ depuis shared/cm-core/api-app.ts : ne le modifiez pas ici (node shared/sync.mjs).
// L'application elle-même : configuration (limites des plateformes, fonctions ouvertes), tiroirs de comptes, version
// de l'API, textes légaux à accepter, « Quoi de neuf », avis, préférences du compte (nom de l'espace perso,
// apparence). Types des réponses et appels, communs au site (cm/src/api.ts, api/admin.ts, palette.ts) et à l'app
// (mobile/src/lib/api.ts) : chaque projet passe son transport et ce qui le distingue (`appCalls(t, {
// newsPlatform, client })` : nouveautés « web » ou « app », ce que le client dit de lui-même avec un avis).
// Restent dans chaque projet : la logique d'apparence (appearance-logic.ts, différente des deux côtés), la lecture
// d'un texte légal et l'administration (site), le formulaire public avec anti-robot (site).
// Contrats : api/src/routers/cm.py (config, spaces), cm_admin_public.py (légal, nouveautés), cm_mobile.py (avis),
// cm_team.py (profile).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, type Transport } from './api-base.ts'
import { spacesPath } from './api-paths.ts'
import type { Storage } from './api-drive.ts'
import type { Platform, PostKind, StatMetric } from './platforms.ts'
import type { CmRole } from './types.ts'

/** Configuration (GET /api/cm/config) : plateformes ouvertes, limites, fonctions ouvertes à la personne. */
export interface Config {
  tiktok: boolean; youtube: boolean; instagram_api: boolean; max_upload_bytes: number; part_size: number
  tiktok_title_max: number; youtube_title_max: number; youtube_max_duration_sec: number; youtube_daily_posts: number
  instagram_caption_max: number; instagram_max_duration_sec: number; tiktok_stats: boolean
  /** Threads et Pages Facebook (absents : serveur plus ancien, connexion indisponible). */
  threads?: boolean; facebook?: boolean; threads_text_max?: number; threads_max_duration_sec?: number
  threads_image_max_bytes?: number; threads_carousel_max?: number; facebook_description_max?: number
  facebook_reel_max_sec?: number; facebook_image_max_bytes?: number
  /** Nature de publication → plateformes qui l'acceptent. */
  post_kinds?: Partial<Record<PostKind, Platform[]>>
  /** Chiffres relevés par plateforme (miroir de GET /stats → metrics), s'il est donné ; sinon le registre commun. */
  stats_metrics?: Partial<Record<Platform, StatMetric[]>>
  /** Fonctions ouvertes à la personne connectée. Absent : fermé. */
  features?: {
    /** Étiquettes des commentaires (docs/CM_FLAGS.md). */
    flags?: boolean
    /** Références des publications ({url_music}… dans les mots-clés : GET /references, PATCH /posts references). */
    references?: boolean
    /** « Traité MCP » (agent_*) séparé du statut « Traité interface » : champ `agent`, filtre `agent=done|todo`. */
    agent_status?: boolean
    /** Essais Instagram sans limite (Administration → Utilisateurs) : pas de plafond de versions d'essai. */
    ig_trials_unlimited?: boolean
    /** Annoncés pour les routines (docs/CM_ROUTINES.md §5 quater et §11) : messages privés par id de la personne,
     *  chiffres v2 de GET /videos, contrôle des droits musicaux d'Instagram. */
    dm_routine?: boolean; stats_v2?: boolean; copyright_check?: boolean
  }
  /** Plateformes sans publication programmée (Administration → Diffusion) : à l'heure prévue, la cible passe « à
   *  publier à la main ». Ids du serveur (une plateforme que ce client ne connaît pas encore peut y figurer). */
  manual_platforms?: string[]
}

/** Tiroir de comptes (GET /api/cm/spaces) : le mien (`org_id: null`), puis un par personne qui m'a partagé un groupe
 *  (`org_id: -N`, nom « Comptes de <nom> »). Règles communes : spaces.ts. */
export interface Space {
  org_id: number | null; name: string | null; role: string | null; cm_role?: CmRole; group_ids?: number[] | null; owner?: boolean
  owner_name?: string | null; accounts?: number; storage?: Storage | null
}

// ---- Textes légaux versionnés (bandeau « Nos conditions évoluent »)
export type LegalKind = 'terms' | 'privacy' | 'sales'
/** Version à accepter ; `url` : page du site. */
export interface PendingLegal {
  id: number; kind: LegalKind; version: number; title: string; summary: string | null
  published_at: string; effective_at: string; in_force: boolean; requires_acceptance: boolean; url: string
}

/** « Quoi de neuf » : nouveauté publiée pour tous, le site seul (`web`) ou l'app seule (`app`). */
export interface NewsItem { id: number; title: string; body: string; platform: 'all' | 'web' | 'app'; date: string; new: boolean }

/** Raison d'un abandon (question courte en quittant « Nouvelle publication » dans l'app). */
export type AbandonReason = 'no_video' | 'too_complex' | 'when' | 'accounts' | 'other'
/** Ce que le site ou l'app dit de lui-même avec un avis (version, build, mise à jour, téléphone) ; le serveur y
 *  ajoute la sienne et le système lu dans l'agent du navigateur. */
export interface FeedbackClient { platform: string; os?: string; app_version?: string; app_build?: string; bundle?: string }

/** Préférences du compte (GET / PATCH /api/cm/profile), communes au site et à l'app : nom que voient les personnes
 *  avec qui je partage, nom de l'espace perso, couleur, thème (gardé pour les anciennes versions de l'app : le
 *  site et l'app récents le gardent sur l'appareil), langue ; `prefs_rev` : numéro de l'apparence, un appareil ne
 *  réapplique que s'il a changé. */
export interface Profile {
  perso_name: string | null; display_name: string | null
  palette: 'warm' | 'ocean' | 'forest'; theme: 'system' | 'light' | 'dark'; language: 'system' | 'fr' | 'en'; prefs_rev: number
}
export type AppearanceIn = Partial<Pick<Profile, 'palette' | 'theme' | 'language'>>

/** Appels de l'application, sur le transport du projet. `newsPlatform` : nouveautés du site (`web`) ou de l'app
 *  (`app`) ; `client` : ce que ce client dit de lui-même avec un avis. */
export function appCalls(t: Transport, opts: { newsPlatform: 'web' | 'app'; client: () => FeedbackClient }) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  const feedback = (body: Record<string, unknown>) => send<{ ok: boolean }>('POST', '/api/cm/mobile/feedback', { ...body, client: opts.client() })
  return {
    getConfig: () => t.call<Config>('/api/cm/config'),
    getSpaces: () => t.call<Space[]>(spacesPath()),
    /** Version de l'API (GET /api/version, ex. « v1.1.2 ») ; null si elle ne répond pas. */
    getApiVersion: () => t.call<{ version: string }>('/api/version').then(r => r.version, () => null),

    getLegalPending: () => t.call<{ pending: PendingLegal[] }>('/api/cm/legal/pending'),
    acceptLegal: (ids: number[]) => send<{ pending: PendingLegal[] }>('POST', '/api/cm/legal/accept', { ids }),

    getNews: () => t.call<NewsItem[]>(`/api/cm/changelog?platform=${opts.newsPlatform}`),
    getNewsUnseen: () => t.call<{ unseen: number }>(`/api/cm/changelog/unseen?platform=${opts.newsPlatform}`),
    markNewsSeen: () => send<{ ok: boolean }>('POST', '/api/cm/changelog/seen'),

    /** « Donner mon avis » : texte libre, lu par l'administration (copie par e-mail à l'équipe). */
    sendGeneralFeedback: (text: string) => feedback({ context: 'general', text }),
    /** Question courte au moment d'un abandon (« Nouvelle publication » de l'app). */
    sendAbandonFeedback: (reason: AbandonReason, text?: string) => feedback({ context: 'new_post_abandon', reason, text: text || undefined }),

    getProfile: () => t.call<Profile>('/api/cm/profile'),
    /** Couleur, thème, langue : seulement les champs envoyés ; `prefs_rev` augmente si l'un change. */
    patchAppearance: (body: AppearanceIn) => send<Profile>('PATCH', '/api/cm/profile', body),
  }
}
