// FICHIER COPIÉ depuis shared/cm-core/socle/types-widgets.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Réponse de GET /api/cm/widgets (api/src/cm/apps/content/widgets/service.py), lue par les widgets de l'app.
import type { Platform } from './types.ts'

export type Verdict = 'better' | 'worse' | 'usual'
export interface WidgetAccount {
  key: string; platform: Platform; id: number; name: string | null; avatar_url: string | null; needs_reconnect: boolean
  followers: number | null; followers_delta: number | null; views: number | null; views_delta: number | null; likes: number | null
  likes_delta?: number | null; videos?: number | null; videos_delta?: number | null
}
export interface WidgetData {
  generated_at: string
  accounts: WidgetAccount[]
  totals: {
    followers: number | null; followers_delta: number | null; views: number | null; views_delta: number | null; likes: number | null
    likes_delta?: number | null; videos?: number | null; videos_delta?: number | null
  }
  upcoming: { id: number; post_id: number; platform: Platform; account_id: number; account_name: string | null; title: string; kind: string; scheduled_at: string }[]
  upcoming_count: number
  comments: { unread: number; latest: { id: number; platform: Platform; account_id: number; account_name: string | null; author: string | null; text: string; published_at: string | null }[] }
  failed: number
  last_video: null | {
    id: number; platform: Platform; account_id: number; account_name: string | null; title: string | null; thumbnail_url: string | null
    published_at: string; views: number | null; likes: number | null; comments: number | null
    compare: null | { hours: number; sample: number; views_usual: number | null; views_ratio: number | null; views_verdict: Verdict | null; likes_usual: number | null; likes_ratio: number | null; likes_verdict: Verdict | null }
  }
}
