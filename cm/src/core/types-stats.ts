// FICHIER COPIÉ depuis shared/cm-core/types-stats.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { Account } from './types-accounts.ts'
import type { Video } from './types-library.ts'
import type { GroupColor, Platform } from './types.ts'

export interface CalendarDay { day: string; followers: number | null; views: number | null; followers_delta: number | null; views_delta: number | null }
export type Metric = 'followers' | 'views' | 'likes' | 'comments' | 'shares' | 'saves'
export interface StatRow {
  posts: number; views: number | null; likes: number | null; comments: number | null; shares: number | null
  saves: number | null; interactions: number | null; engagement_rate: number | null; avg_views: number | null
  followers: number | null; followers_delta: number | null
}
export interface PlatformStats extends StatRow { platform: Platform; accounts: number; metrics: Metric[] }
export interface AccountStats extends StatRow { platform: Platform; id: number; name: string | null; avatar_url: string | null; stats_available: boolean }
/** Tableau « Par groupe » : chiffres des comptes du périmètre additionnés par groupe (un compte de deux groupes compte
 *  dans les deux). */
export interface GroupStats extends StatRow { id: number; name: string; color: GroupColor | null; avatar_url: string | null; accounts: number; platforms: Platform[] }
export interface DetailedStats {
  days: number; totals: StatRow & { accounts: number }; platforms: PlatformStats[]; accounts: AccountStats[]
  /** Absent sur une API plus ancienne. */
  groups?: GroupStats[]
  posts: { platform: Platform; published_at: string; views: number | null; interactions: number }[]
  metrics: Record<Platform, Metric[]>
}

/** Un jour : cumul (`views`, `followers`) et gain du jour (`*_gained`, calculé compte par compte : null le jour où un
 *  compte apparaît, abonnés négatifs possibles). */
export interface SeriesValues { views: number | null; followers: number | null; views_gained: number | null; followers_gained: number | null
  // Vidéos publiées : ce jour-là, et cumul depuis le début de la série (absent : plateforme sans vidéo sur la période).
  posts?: number | null; posts_gained?: number | null }

export interface Overview {
  days: number
  totals: { views: number | null; followers: number | null; likes: number | null; views_gained: number | null; followers_gained?: number | null
    accounts: number; upcoming: number; published: number; failed_recent: number }
  series: SeriesPoint[]; accounts: Account[]; top_videos: Video[]
}

export interface SeriesPoint extends SeriesValues { day: string; by_platform: Partial<Record<Platform, SeriesValues>> }
