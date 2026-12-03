// FICHIER COPIÉ depuis shared/cm-core/api-stats.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Chiffres : vue d'ensemble, vidéos relevées, statistiques détaillées, fiche vidéo. Types des réponses de l'API et
// appels, communs au site (cm/src/api.ts) et à l'app (mobile/src/lib/api.ts) : chaque projet passe son transport
// (`statsCalls({ call, callPage })`) et réexporte les fonctions sous les mêmes noms qu'avant.
// Restent au site seul : l'import d'un export TikTok Studio (FormData) et l'entonnoir (getFunnel, dont le type est ici).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { scopeQuery as q, type Order, type ListOpts, type ScopeArg, type Transport } from './api-base.ts'
import type { Platform, StatMetric } from './platforms.ts'
import type { GroupColor } from './types.ts'
import type { Account } from './api-accounts.ts'
import type { Asset } from './api-library.ts'

/** Chiffres d'un compte (dernier relevé). */
export interface Stats {
  followers: number | null; views: number | null; likes: number | null; videos: number | null
  updated_at: string | null; error: string | null; delta_followers?: number | null; delta_views?: number | null
  /** « export » : chiffres d'un export TikTok Studio, affichés tant que l'API ne les donne pas (site). */
  source?: 'api' | 'export'
}
/** Vidéo relevée chez la plateforme (publiée ou non depuis Chapote), avec ses chiffres. */
export interface Video {
  id: number; platform: Platform; account_id: number; account_name: string | null; external_id: string
  title: string | null; url: string | null; thumbnail_url: string | null; published_at: string | null
  duration_sec: number | null; views: number | null; likes: number | null; comments: number | null
  shares: number | null; saves: number | null; via_chapote: boolean
}
/** Un jour : cumul (`views`, `followers`) et gain du jour (`*_gained`, calculé compte par compte : null le jour où un
 *  compte apparaît, abonnés négatifs possibles). Le serveur envoie toujours les gains (cm.py, série de /overview). */
export interface SeriesValues { views: number | null; followers: number | null; views_gained: number | null; followers_gained: number | null }
export interface SeriesPoint extends SeriesValues { day: string; by_platform: Partial<Record<Platform, SeriesValues>> }
export interface Overview {
  days: number
  totals: { views: number | null; followers: number | null; likes: number | null; views_gained: number | null; followers_gained?: number | null
    accounts: number; upcoming: number; published: number; failed_recent: number }
  series: SeriesPoint[]; accounts: Account[]; top_videos: Video[]
}

export interface StatRow {
  posts: number; views: number | null; likes: number | null; comments: number | null; shares: number | null
  saves: number | null; interactions: number | null; engagement_rate: number | null; avg_views: number | null
  followers: number | null; followers_delta: number | null
}
export interface PlatformStats extends StatRow { platform: Platform; accounts: number; metrics: StatMetric[] }
export interface AccountStats extends StatRow { platform: Platform; id: number; name: string | null; avatar_url: string | null; stats_available: boolean }
/** Tableau « Par groupe » : chiffres des comptes du périmètre additionnés par groupe (un compte de deux groupes compte
 *  dans les deux). */
export interface GroupStats extends StatRow { id: number; name: string; color: GroupColor | null; avatar_url: string | null; accounts: number; platforms: Platform[] }
export interface DetailedStats {
  days: number; totals: StatRow & { accounts: number }; platforms: PlatformStats[]; accounts: AccountStats[]
  /** Absent sur une API plus ancienne. */
  groups?: GroupStats[]
  posts: { platform: Platform; published_at: string; views: number | null; interactions: number }[]
  metrics: Record<Platform, StatMetric[]>
}

/** Fiche vidéo : la même vidéo sur chaque plateforme. */
export interface SheetVideo extends Video { embed: string | null; comments_stored: number }
export interface VideoSheet {
  id: number; title: string | null; caption: string | null; post_id: number | null; videos: SheetVideo[]
  totals: { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null }
  asset: Asset | null
}

/** Chiffres d'une période d'export TikTok Studio (jours importés) : GET /stats/funnel, appelé par le site seul. */
export interface FunnelRow {
  views: number | null; profile_views: number | null; followers_gained: number | null; likes: number | null
  comments: number | null; shares: number | null; viewers: number | null; new_viewers: number | null; returning_viewers: number | null
}
export interface Funnel {
  days: number; totals: FunnelRow | null; series: (FunnelRow & { day: string })[]
  accounts: (FunnelRow & { id: number; name: string | null; first_day: string; last_day: string; updated_at: string; followers: number | null })[]
}

/** Tri et filtre des vidéos relevées (type littéral : passé tel quel à scopeQuery). */
export type VideosOpts = { platform?: string; sort?: string; order?: Order; limit?: number; days?: number }
export type VideosPageOpts = { platform?: string; sort?: string; order?: Order; q?: string; limit?: number; cursor?: string | null }

/** Appels des chiffres, sur le transport du projet. */
export function statsCalls(t: Transport) {
  return {
    getOverview: (s: ScopeArg, days: number) => t.call<Overview>(`/api/cm/overview${q(s, { days })}`),
    getVideos: (s: ScopeArg, opts: VideosOpts) => t.call<Video[]>(`/api/cm/videos${q(s, opts)}`),
    getVideosPage: (s: ScopeArg, opts: VideosPageOpts) =>
      t.callPage<Video>(`/api/cm/videos${q(s, { ...opts, cursor: opts.cursor || undefined })}`),
    getStats: (s: ScopeArg, days: number, opts: ListOpts = {}) => t.call<DetailedStats>(`/api/cm/stats${q(s, { days, ...opts })}`),
    /** Périmètre complet ou tiroir seul (l'app passe le tiroir, le site le périmètre affiché). */
    getVideoSheet: (s: ScopeArg, id: number) => t.call<VideoSheet>(`/api/cm/videos/${id}/sheet${q(s)}`),
  }
}
