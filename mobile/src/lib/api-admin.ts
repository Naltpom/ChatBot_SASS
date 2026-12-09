// Ce que l'administration de la plateforme publie pour tout le monde, côté app : « Quoi de neuf » (nouveautés de
// l'app) et les nouvelles versions des textes légaux à accepter. Contrats : api/src/routers/cm_admin_public.py.
import type { Platform } from './api'
import { call } from './http'
import type { AdminStorageOverview, AdminStorageQuota, AdminStorageQuotaImpact, AdminStorageQuotaPage, AdminStorageSeries } from '../core/types.ts'
import { adminUserPlatformsPath, type AdminNetwork } from '../core/network-admin.ts'
import {
  ADMIN_MCP_PATH, adminFeaturePath, adminUserFeaturePath, adminUserMcpPath, type FeatureChannel, type McpAccess, type McpFeatureState,
  type McpGlobal,
} from '../core/mcp-access.ts'

export interface NewsItem { id: number; title: string; body: string; platform: 'all' | 'web' | 'app'; date: string; new: boolean }
export const getNews = () => call<NewsItem[]>('/api/cm/changelog?platform=app')
export const getNewsUnseen = () => call<{ unseen: number }>('/api/cm/changelog/unseen?platform=app')
export const markNewsSeen = () => call<{ ok: boolean }>('/api/cm/changelog/seen', { method: 'POST' })

/** Version d'un texte légal à accepter (bandeau « Nos conditions évoluent ») ; `url` : page du site. */
export interface PendingLegal {
  id: number; kind: 'terms' | 'privacy' | 'sales'; version: number; title: string; summary: string | null
  published_at: string; effective_at: string; in_force: boolean; requires_acceptance: boolean; url: string
}
export const getLegalPending = () => call<{ pending: PendingLegal[] }>('/api/cm/legal/pending')
export const acceptLegal = (ids: number[]) =>
  call<{ pending: PendingLegal[] }>('/api/cm/legal/accept', { method: 'POST', body: JSON.stringify({ ids }) })

// ---------- Administration de la plateforme (admins de CM, /api/cm/admin/…) ----------
// Mêmes routes et mêmes types que le site (cm/src/api/admin.ts). Chaque appel passe par `adminCall`
// (features/admin/stepup.tsx) : re-vérification par le second facteur si l'API la demande.
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export type StoryStatus = 'idea' | 'planned' | 'in_progress' | 'done' | 'dropped'
export type StoryPriority = 'high' | 'medium' | 'low'
export type LegalKind = 'terms' | 'privacy' | 'sales'
export type Level = 'critique' | 'important' | 'info'

export interface AdminDashboard {
  notifications: { types: number; overridden: number }
  legal: { kind: LegalKind; title: string; current: number | null; upcoming: number | null; draft: boolean }[]
  changelog: { published: number; drafts: number; last: string | null }
  stories: Record<StoryStatus, number>
  diffusion?: { manual: string[] }
  users?: { total: number; waitlist: number; overrides: number }
}
export const getAdminDashboard = () => call<AdminDashboard>('/api/cm/admin')

// Diffusion par plateforme
export interface AdminDiffusion { platform: string; label: string; scheduled: boolean; updated_at: string | null }
export const getAdminDiffusion = () => call<AdminDiffusion[]>('/api/cm/admin/diffusion')
export const setAdminDiffusion = (platform: string, scheduled: boolean) =>
  send<AdminDiffusion[]>('PUT', `/api/cm/admin/diffusion/${platform}`, { scheduled })

// Niveaux des notifications
export interface AdminNotifType {
  key: string; label: string; description: string; category: string; category_label: string
  level: Level; default_level: Level; overridden: boolean; email_offered: boolean; always: string[]
  defaults: { phone: boolean; web: boolean; email: boolean }
}
export interface AdminLevels { types: AdminNotifType[]; levels: { key: Level; label: string }[] }
export const getAdminLevels = () => call<AdminLevels>('/api/cm/admin/notifications')
export const setAdminLevel = (key: string, level: Level) => send<AdminLevels>('PUT', `/api/cm/admin/notifications/${key}`, { level })
export const resetAdminLevel = (key: string) => send<AdminLevels>('DELETE', `/api/cm/admin/notifications/${key}`)

// Textes légaux
export interface LegalDraft {
  id: number; content: string; content_en: string | null; summary: string | null; summary_en: string | null
  effective_at: string | null; requires_acceptance: boolean; notify: boolean; updated_at: string
}
export interface LegalVersionRow {
  id: number; kind: LegalKind; version: number; title: string; summary: string | null; published_at: string; effective_at: string
  in_force: boolean; requires_acceptance: boolean; url: string; notify: boolean
  audience?: number; accepted?: number; emails?: { total: number; sent: number; failed: number; done: boolean }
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

// Nouveautés (« Quoi de neuf »)
export interface AdminNews {
  id: number; title: string; title_en: string | null; body: string; body_en: string | null
  platform: 'all' | 'web' | 'app'; published: boolean; date: string; state: 'draft' | 'scheduled' | 'published'
}
export type NewsFields = Partial<Pick<AdminNews, 'title' | 'title_en' | 'body' | 'body_en' | 'platform' | 'published' | 'date'>>
export const getAdminNews = () => call<AdminNews[]>('/api/cm/admin/changelog')
export const createAdminNews = (fields: NewsFields) => send<AdminNews>('POST', '/api/cm/admin/changelog', fields)
export const updateAdminNews = (id: number, fields: NewsFields) => send<AdminNews>('PATCH', `/api/cm/admin/changelog/${id}`, fields)
export const deleteAdminNews = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/changelog/${id}`)

// User stories
export interface UserStory {
  id: number; title: string; story: string; details: string | null; area: string | null
  status: StoryStatus; priority: StoryPriority; created_at: string; updated_at: string
}
export type StoryFields = Partial<Pick<UserStory, 'title' | 'story' | 'details' | 'area' | 'status' | 'priority'>>
export interface StoryActor { kind: 'human' | 'service' | null; client: string | null; user_id: number | null; name: string | null; label: string }
export interface StoryEvent {
  id: number; story_id: number | null; story_ref: number; story_title: string | null
  kind: 'created' | 'status' | 'edited' | 'priority' | 'comment' | 'media' | 'deleted'
  field: string | null; old_value: string | null; new_value: string | null; actor: StoryActor; created_at: string
}
export interface StoryComment { id: number; story_id: number; body: string; author: StoryActor; created_at: string; edited_at: string | null }
export interface StoryMedia {
  id: number; story_id: number; comment_id: number | null; filename: string; content_type: string
  kind: 'image' | 'svg' | 'pdf' | 'mermaid' | 'file'; size: number; caption: string | null; uploaded_by: StoryActor; url: string; created_at: string
}
export interface UserStoryDetail extends UserStory { comments: StoryComment[]; media: StoryMedia[]; history: StoryEvent[] }
export const getUserStories = () => call<UserStory[]>('/api/cm/admin/user-stories')
export const getUserStory = (id: number) => call<UserStoryDetail>(`/api/cm/admin/user-stories/${id}`)
export const createUserStory = (fields: StoryFields) => send<UserStory>('POST', '/api/cm/admin/user-stories', fields)
export const updateUserStory = (id: number, fields: StoryFields) => send<UserStory>('PATCH', `/api/cm/admin/user-stories/${id}`, fields)
export const deleteUserStory = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/user-stories/${id}`)
export const addStoryComment = (id: number, body: string) => send<StoryComment>('POST', `/api/cm/admin/user-stories/${id}/comments`, { body })

// Utilisateurs et fonctionnalités
export type AdminApp = 'content' | 'community' | 'clip' | 'chain'
export type FeatureKind = 'access' | 'feature'
export interface AdminFeature {
  key: string; label: string; description: string; auto: string; default: boolean | null; users_on: number; users_off: number
  app?: AdminApp; kind?: FeatureKind
}
export type FeatureSource = 'user' | 'default' | 'plan' | 'auto'
export interface FeatureState { on: boolean; source: FeatureSource; override: boolean | null; note: string | null }
export type MemberStatus = 'active' | 'waitlist' | 'blocked'
export type MemberRole = 'member' | 'admin' | 'service'
export interface AdminUser {
  id: number; email: string; name: string; avatar_url: string | null; created_at: string; last_login: string | null
  is_active: boolean; is_superadmin: boolean; is_staff: boolean; cm_access: 'beta' | 'actif' | null
  access: 'ok' | 'waitlist' | 'maintenance'; waitlist: boolean; features: Record<string, FeatureState>
  owner?: boolean; role?: MemberRole; status?: MemberStatus | null
  accounts?: { count: number; platforms: string[] }; overrides?: number; mcp_enabled?: boolean
}
export type UsersFilter = 'all' | 'admin' | 'waitlist' | 'blocked' | 'beta' | 'override'
export interface AdminUsers {
  total: number; offset: number; limit: number; items: AdminUser[]; features: AdminFeature[]
  counts?: { total: number; waitlist: number; overrides: number }
}
export type UsersSort = 'joined' | 'seen' | 'name'
export function getAdminUsers(p: { q?: string; filter?: UsersFilter; sort?: UsersSort; app?: AdminApp | null; offset?: number } = {}) {
  const qs = new URLSearchParams()
  if (p.q) qs.set('q', p.q)
  if (p.filter && p.filter !== 'all') qs.set('filter', p.filter)
  if (p.sort && p.sort !== 'joined') qs.set('sort', p.sort)
  if (p.app) qs.set('app', p.app)
  if (p.offset) qs.set('offset', String(p.offset))
  const s = qs.toString()
  return call<AdminUsers>(`/api/cm/admin/users${s ? `?${s}` : ''}`)
}
/** `channel` mcp : réglage global du MCP, rendu vu du canal mcp (`default`, `users_on`, `users_off`). */
export const setFeatureDefault = (key: string, value: boolean | null, channel?: FeatureChannel) =>
  send<AdminFeature>('PUT', adminFeaturePath(key, channel), { default: value })
/** Réglage global du MCP de chaque fonctionnalité, briques comprises (null : suit l'app). */
export const getFeatureMcpDefaults = () =>
  call<{ mcp_default: Record<string, boolean | null> }>('/api/cm/admin/features').then(r => r.mcp_default)
/** `channel` mcp : exception MCP seule, le réglage de l'app ne bouge pas. */
export const setUserFeature = (userId: number, key: string, enabled: boolean | null, channel?: FeatureChannel) =>
  send<AdminUser>('PUT', adminUserFeaturePath(userId, key, channel), { enabled })
/** « MCP disponible » d'une personne ; rend le profil. */
export const setUserMcp = (userId: number, enabled: boolean) => send<AdminProfile>('PUT', adminUserMcpPath(userId), { enabled })
/** Interrupteur global du MCP (coupé sans réglage). Note vide : effacée ; allumer sans adresse https : 409. */
export const getMcpGlobal = () => call<McpGlobal>(ADMIN_MCP_PATH)
export const setMcpGlobal = (enabled: boolean, note: string | null) => send<McpGlobal>('PUT', ADMIN_MCP_PATH, { enabled, note })
export const setUserMembership = (userId: number, body: { status?: MemberStatus; role?: Exclude<MemberRole, 'service'> }) =>
  send<AdminUser>('PUT', `/api/cm/admin/users/${userId}/membership`, body)
/** Accès donné avec l'e-mail de bienvenue (route de la bêta, adhésion active aussi). */
export const giveAccessWithEmail = (userId: number) =>
  send<{ user_id: number; cm_access: string | null }>('POST', `/api/cm/launch/admin/${userId}/access`, { access: 'beta', email: true })

// Profil d'une personne et quotas des comptes connectés
/** Fonctionnalité telle que la personne la reçoit (profil). */
export interface UserFeature {
  key: string; label: string; description: string; kind: FeatureKind; auto: string; default: boolean | null
  on: boolean; source: FeatureSource; override: boolean | null; note: string | null; group?: string; mcp?: McpFeatureState
}
export interface ProfileApp { app: AdminApp; access: UserFeature | null; features: UserFeature[] }
export interface QuotaRule { platform: string; kind: string; max_posts: number | null; updated_at?: string | null }
export interface QuotaUsage {
  kind: string; used: number; used_kind: number; limit: number | null; source: 'personal' | 'global' | null
  rule: { platform: string; kind: string } | null; personal: number | null; ratio: number | null
}
export interface QuotaAccount {
  platform: Platform; id: number; name: string; slug: string; avatar_url: string | null; connected_at: string | null
  owner: { id: number; name: string | null; email: string } | null; personal_rules: boolean
  kinds: QuotaUsage[]; max_ratio: number | null
}
export interface AdminProfile extends Omit<AdminUser, 'accounts'> {
  apps: ProfileApp[]; accounts: QuotaAccount[]; quota_rules: QuotaRule[]; mcp?: McpAccess
}
export interface QuotaPlatform {
  platform: Platform; label: string; kinds: string[]; known_limit: { max: number | null; per: 'space' | 'checked_on_send' } | null
}
export interface AdminQuotas {
  kinds: string[]; platforms: QuotaPlatform[]; cm_daily_posts: { max: number; per: 'space' }
  rules: QuotaRule[]; personal_rules: (QuotaRule & { user: { id: number; name: string | null; email: string } | null })[]
  accounts?: { total: number; offset: number; limit: number; items: QuotaAccount[] }
}
export type QuotaRuleInput = Pick<QuotaRule, 'platform' | 'kind' | 'max_posts'>
export const getAdminUser = (id: number) => call<AdminProfile>(`/api/cm/admin/users/${id}`)
/** Réseaux d'une personne : accès, natures et quotas (section « Réseaux » du profil). */
export const getAdminUserNetworks = (id: number) => call<AdminNetwork[]>(adminUserPlatformsPath(id))
export const setUserQuotas = (id: number, rules: QuotaRuleInput[]) => send<AdminProfile>('PUT', `/api/cm/admin/users/${id}/quotas`, { rules })
export function getAdminQuotas(p: { platform?: string | null; near?: boolean; personal?: boolean; q?: string; offset?: number } = {}) {
  const qs = new URLSearchParams()
  if (p.platform) qs.set('platform', p.platform)
  if (p.near) qs.set('near', '1')
  if (p.personal) qs.set('personal', '1')
  if (p.q) qs.set('q', p.q)
  if (p.offset) qs.set('offset', String(p.offset))
  const s = qs.toString()
  return call<AdminQuotas>(`/api/cm/admin/quotas${s ? `?${s}` : ''}`)
}
export const setGlobalQuotas = (rules: QuotaRuleInput[]) => send<AdminQuotas>('PUT', '/api/cm/admin/quotas', { rules })

// Stockage des médias : quota par défaut, exceptions par personne, espace occupé par jour (api/src/routers/cm_admin_storage.py)
export const getStorageOverview = () => call<AdminStorageOverview>('/api/cm/admin/storage')
/** `quota_bytes` null : sans limite. Rend l'état global. */
export const setStorageDefault = (quota_bytes: number | null) =>
  send<AdminStorageOverview>('PUT', '/api/cm/admin/storage/default-quota', { quota_bytes })
/** Effet d'un quota avant de le poser : sur les tiroirs qui suivent le quota par défaut, ou sur ceux de `userId`. */
export function getStorageQuotaImpact(quota_bytes: number, userId?: number) {
  const qs = new URLSearchParams({ quota_bytes: String(quota_bytes) })
  if (userId != null) qs.set('user_id', String(userId))
  return call<AdminStorageQuotaImpact>(`/api/cm/admin/storage/quota-impact?${qs}`)
}
export function getStorageQuotas(p: { q?: string; offset?: number } = {}) {
  const qs = new URLSearchParams()
  if (p.q) qs.set('q', p.q)
  if (p.offset) qs.set('offset', String(p.offset))
  const s = qs.toString()
  return call<AdminStorageQuotaPage>(`/api/cm/admin/storage/quotas${s ? `?${s}` : ''}`)
}
/** `quota_bytes` 0 : sans limite. */
export const setStorageQuota = (userId: number, quota_bytes: number, note: string | null) =>
  send<AdminStorageQuota>('PUT', `/api/cm/admin/storage/quotas/${userId}`, { quota_bytes, note })
export const deleteStorageQuota = (userId: number) => send<{ deleted: boolean }>('DELETE', `/api/cm/admin/storage/quotas/${userId}`)
/** Espace occupé jour par jour sur les `days` derniers jours ; `user_id` : les tiroirs de la personne. */
export function getStorageSeries(p: { days?: number; user_id?: number } = {}) {
  const qs = new URLSearchParams()
  if (p.days) qs.set('days', String(p.days))
  if (p.user_id) qs.set('user_id', String(p.user_id))
  const s = qs.toString()
  return call<AdminStorageSeries>(`/api/cm/admin/storage/series${s ? `?${s}` : ''}`)
}

// RGPD : effacer tout ce que Chapote garde sur un compte réseau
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

// Re-vérification du téléphone (api/src/routers/cm_mobile.py, POST /step-up) : défi de /api/auth/2fa/step-up,
// puis code ou empreinte ; rend une session `mfa` d'une heure.
export interface StepUpChallenge { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } }
export const stepUpChallenge = () => send<StepUpChallenge>('POST', '/api/auth/2fa/step-up')
export const stepUpVerify = (body: { challenge: string; method: 'totp' | 'recovery' | 'biometric'; code?: string; key_id?: number; secret?: string }) =>
  send<{ session: string; expires_in: number }>('POST', '/api/cm/mobile/step-up', body)
