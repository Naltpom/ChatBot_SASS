// Appels de l'administration de la plateforme (superadmin, /api/cm/admin/…) et de ce qu'elle publie pour tout le
// monde : textes légaux versionnés (lecture publique, acceptation) et « Quoi de neuf ». Contrats :
// api/src/routers/cm_admin.py et cm_admin_public.py.
import { call, type Platform } from '../api'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

// ---------- Textes légaux ----------
export type LegalKind = 'terms' | 'privacy' | 'sales'
/** Une version publiée, telle que la lit tout le monde (contenu en Markdown, dans la langue du site). */
export interface LegalDoc {
  kind: LegalKind; version: number; title: string; content: string; summary: string | null
  published_at: string; effective_at: string; in_force: boolean; requires_acceptance: boolean; url: string
  upcoming: { version: number; effective_at: string; url: string } | null
}
/** Version à accepter (bandeau « Nos conditions évoluent »). */
export type PendingLegal = Omit<LegalDoc, 'content' | 'upcoming'> & { id: number }

/** Version en vigueur (ou la version demandée) ; null s'il n'y en a pas : la page garde son texte d'origine. */
export async function getLegal(kind: LegalKind, version?: number | null): Promise<LegalDoc | null> {
  try { return await call<LegalDoc>(`/api/cm/legal/${kind}${version ? `?version=${version}` : ''}`) }
  catch (e) { if ((e as { status?: number }).status === 404) return null; throw e }
}
export const getLegalPending = () => call<{ pending: PendingLegal[] }>('/api/cm/legal/pending')
export const acceptLegal = (ids: number[]) => send<{ pending: PendingLegal[] }>('POST', '/api/cm/legal/accept', { ids })

// ---------- Quoi de neuf ----------
export interface NewsItem { id: number; title: string; body: string; platform: 'all' | 'web' | 'app'; date: string; new: boolean }
export const getNews = () => call<NewsItem[]>('/api/cm/changelog?platform=web')
export const getNewsUnseen = () => call<{ unseen: number }>('/api/cm/changelog/unseen?platform=web')
export const markNewsSeen = () => send<{ ok: boolean }>('POST', '/api/cm/changelog/seen')

// ---------- Administration ----------
export type Level = 'critique' | 'important' | 'info'
export interface AdminDashboard {
  notifications: { types: number; overridden: number }
  legal: { kind: LegalKind; title: string; current: number | null; upcoming: number | null; draft: boolean }[]
  changelog: { published: number; drafts: number; last: string | null }
  stories: Record<StoryStatus, number>
  /** Plateformes sans publication programmée (Administration → Diffusion). Absent : API plus ancienne. */
  diffusion?: { manual: string[] }
}
export const getAdminDashboard = () => call<AdminDashboard>('/api/cm/admin')

export interface AdminNotifType {
  key: string; label: string; description: string; category: string; category_label: string
  level: Level; default_level: Level; overridden: boolean; email_offered: boolean; always: string[]
  defaults: { phone: boolean; web: boolean; email: boolean }
}
export interface AdminLevels { types: AdminNotifType[]; levels: { key: Level; label: string }[] }
export const getAdminLevels = () => call<AdminLevels>('/api/cm/admin/notifications')
export const setAdminLevel = (key: string, level: Level) => send<AdminLevels>('PUT', `/api/cm/admin/notifications/${key}`, { level })
export const resetAdminLevel = (key: string) => send<AdminLevels>('DELETE', `/api/cm/admin/notifications/${key}`)

/** Diffusion d'une plateforme : publication programmée (true) ou à publier à la main (false). */
export interface AdminDiffusion { platform: string; label: string; scheduled: boolean; updated_at: string | null }
export const getAdminDiffusion = () => call<AdminDiffusion[]>('/api/cm/admin/diffusion')
export const setAdminDiffusion = (platform: string, scheduled: boolean) =>
  send<AdminDiffusion[]>('PUT', `/api/cm/admin/diffusion/${platform}`, { scheduled })

export interface LegalDraft {
  id: number; content: string; content_en: string | null; summary: string | null; summary_en: string | null
  effective_at: string | null; requires_acceptance: boolean; notify: boolean; updated_at: string
}
export interface LegalVersionRow extends Omit<LegalDoc, 'upcoming'> {
  id: number; content_en: string | null; summary_en: string | null; notify: boolean
  audience?: number; accepted?: number
  emails?: { total: number; sent: number; failed: number; done: boolean }
}
export interface AdminLegal {
  kind: LegalKind; title: string; url: string; current: number | null; upcoming: number | null
  draft: LegalDraft | null; versions: LegalVersionRow[]
}
export type DraftFields = Partial<Pick<LegalDraft, 'content' | 'content_en' | 'summary' | 'summary_en' | 'requires_acceptance' | 'notify'>> & { effective_at?: string | null }
export const getAdminLegal = () => call<AdminLegal[]>('/api/cm/admin/legal')
export const saveLegalDraft = (kind: LegalKind, fields: DraftFields) => send<AdminLegal[]>('PUT', `/api/cm/admin/legal/${kind}/draft`, fields)
export const deleteLegalDraft = (kind: LegalKind) => send<AdminLegal[]>('DELETE', `/api/cm/admin/legal/${kind}/draft`)
export const publishLegal = (kind: LegalKind) => send<AdminLegal[]>('POST', `/api/cm/admin/legal/${kind}/publish`)

export interface AdminNews {
  id: number; title: string; title_en: string | null; body: string; body_en: string | null
  platform: 'all' | 'web' | 'app'; published: boolean; date: string; state: 'draft' | 'scheduled' | 'published'
}
export type NewsFields = Partial<Pick<AdminNews, 'title' | 'title_en' | 'body' | 'body_en' | 'platform' | 'published' | 'date'>>
export const getAdminNews = () => call<AdminNews[]>('/api/cm/admin/changelog')
export const createAdminNews = (fields: NewsFields) => send<AdminNews>('POST', '/api/cm/admin/changelog', fields)
export const updateAdminNews = (id: number, fields: NewsFields) => send<AdminNews>('PATCH', `/api/cm/admin/changelog/${id}`, fields)
export const deleteAdminNews = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/changelog/${id}`)

// ---------- User stories (fonctionnalités imaginées, pas encore faites) ----------
export type StoryStatus = 'idea' | 'planned' | 'in_progress' | 'done' | 'dropped'
export type StoryPriority = 'high' | 'medium' | 'low'
export interface UserStory {
  id: number; title: string; story: string; details: string | null; area: string | null
  status: StoryStatus; priority: StoryPriority; created_at: string; updated_at: string
}
export type StoryFields = Partial<Pick<UserStory, 'title' | 'story' | 'details' | 'area' | 'status' | 'priority'>>
export const getUserStories = () => call<UserStory[]>('/api/cm/admin/user-stories')
export const createUserStory = (fields: StoryFields) => send<UserStory>('POST', '/api/cm/admin/user-stories', fields)
export const updateUserStory = (id: number, fields: StoryFields) => send<UserStory>('PATCH', `/api/cm/admin/user-stories/${id}`, fields)
export const deleteUserStory = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/user-stories/${id}`)

// RGPD (rgpd@chapote.fr) : effacer tout ce que Chapote garde sur un compte réseau (api/src/routers/cm_admin.py).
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
export const rgpdSearch = (q: string) => call<RgpdSearch>(`/api/cm/admin/rgpd?q=${encodeURIComponent(q)}`)
export const rgpdEraseAccount = (a: Pick<RgpdAccount, 'platform' | 'id'>) =>
  send<{ ok: boolean; targets_deleted: number; posts_deleted: number; archives_deleted: number }>('POST', `/api/cm/admin/rgpd/accounts/${a.platform}/${a.id}/erase`, { confirm: 'EFFACER' })
export const rgpdEraseArchive = (id: number) =>
  send<{ ok: boolean; targets_deleted: number; posts_deleted: number }>('POST', `/api/cm/admin/rgpd/archives/${id}/erase`, { confirm: 'EFFACER' })
