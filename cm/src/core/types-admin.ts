// FICHIER COPIÉ depuis shared/cm-core/types-admin.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { Level } from './types-notifications.ts'
import type { Platform } from './types.ts'

export type LegalKind = 'terms' | 'privacy' | 'sales'
export interface NewsItem { id: number; title: string; body: string; platform: 'all' | 'web' | 'app'; date: string; new: boolean }
export interface AdminNotifType {
  key: string; label: string; description: string; category: string; category_label: string
  level: Level; default_level: Level; overridden: boolean; email_offered: boolean; always: string[]
  defaults: { phone: boolean; web: boolean; email: boolean }
}
export interface AdminLevels { types: AdminNotifType[]; levels: { key: Level; label: string }[] }
/** Diffusion d'une plateforme : publication programmée (true) ou à publier à la main (false). */
export interface AdminDiffusion { platform: string; label: string; scheduled: boolean; updated_at: string | null }
export interface LegalDraft {
  id: number; content: string; content_en: string | null; summary: string | null; summary_en: string | null
  effective_at: string | null; requires_acceptance: boolean; notify: boolean; updated_at: string
}
export type DraftFields = Partial<Pick<LegalDraft, 'content' | 'content_en' | 'summary' | 'summary_en' | 'requires_acceptance' | 'notify'>> & { effective_at?: string | null }
export interface AdminNews {
  id: number; title: string; title_en: string | null; body: string; body_en: string | null
  platform: 'all' | 'web' | 'app'; published: boolean; date: string; state: 'draft' | 'scheduled' | 'published'
}
export type NewsFields = Partial<Pick<AdminNews, 'title' | 'title_en' | 'body' | 'body_en' | 'platform' | 'published' | 'date'>>
export type StoryStatus = 'idea' | 'planned' | 'in_progress' | 'done' | 'dropped'
export type StoryPriority = 'high' | 'medium' | 'low'
export interface UserStory {
  id: number; title: string; story: string; details: string | null; area: string | null
  status: StoryStatus; priority: StoryPriority; created_at: string; updated_at: string
}
export type StoryFields = Partial<Pick<UserStory, 'title' | 'story' | 'details' | 'area' | 'status' | 'priority'>>
/** Auteur d'un changement. `label` : nom de la personne, ou « Claude (jeton de service · <client>) ». */
export interface StoryActor { kind: 'human' | 'service' | null; client: string | null; user_id: number | null; name: string | null; label: string }
export interface StoryComment { id: number; story_id: number; body: string; author: StoryActor; created_at: string; edited_at: string | null }
export interface RgpdAccount {
  platform: Platform; id: number; name: string | null; slug: string
  status: 'connected' | 'update_permissions' | 'expired' | 'disconnected'; org_id: number | null; owner_user_id: number | null
  connected_at: string | null; disconnected_at: string | null; targets: number
}
export interface RgpdArchive {
  id: number; platform: Platform; account_id: number; name: string | null
  org_id: number | null; owner_user_id: number | null; created_at: string; purge_after: string; posts: number; targets: number
}
export interface RgpdSearch { accounts: RgpdAccount[]; archives: RgpdArchive[]; retention_days: number }
/** Adhésion à cm : membre (accès), liste d'attente ou refusée ; rôle membre, admin de cm ou service. */
export type MemberStatus = 'active' | 'waitlist' | 'blocked'
export type MemberRole = 'member' | 'admin' | 'service'
/** `admin` : admins de CM ; `all` : les membres (accès donné). */
export type UsersFilter = 'all' | 'admin' | 'waitlist' | 'blocked' | 'beta' | 'override'
export type UsersSort = 'joined' | 'seen' | 'name'
/** Règle de quota : nombre de publications par compte et par 24 h glissantes ; `*` vise toutes les plateformes ou
 *  toutes les natures. `max_posts` null efface la règle (écriture seulement). */
export interface QuotaRule { platform: string; kind: string; max_posts: number | null; updated_at?: string | null }
/** Quota d'un compte pour une nature. `used` : ce que compte la règle (toutes natures si elle vise `*`) ;
 *  `limit` null = sans limite, 0 = bloqué ; `personal` : la règle personnelle exacte de cette nature. */
export interface QuotaUsage {
  kind: string; used: number; used_kind: number; limit: number | null; source: 'personal' | 'global' | null
  rule: { platform: string; kind: string } | null; personal: number | null; ratio: number | null
}
