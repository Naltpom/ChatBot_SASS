// Appels de l'administration de la plateforme (superadmin, /api/cm/admin/…) et de ce qu'elle publie pour tout le
// monde : textes légaux versionnés (lecture publique, acceptation) et « Quoi de neuf ». Contrats :
// api/src/routers/cm_admin.py et cm_admin_public.py ; « Notre vision » : api/src/routers/cm_vision.py ; stockage des
// médias : api/src/routers/cm_admin_storage.py.
import { ApiError, call, type Platform } from '../api'
import { getLang, t } from '../i18n'
import type { LigneVisionAdmin, VisionPublique } from '../core/vision.ts'
import { adminUserPlatformsPath, type AdminNetwork } from '../core/network-admin.ts'
import {
  ADMIN_MCP_PATH, adminFeaturePath, adminUserFeaturePath, adminUserMcpPath, type McpAccess, type McpFeatureState, type McpGlobal,
} from '../core/mcp-access.ts'
import type {
  AdminStorageMonthly, AdminStorageOverview, AdminStorageQuota, AdminStorageQuotaImpact, AdminStorageQuotaPage, AdminStorageSeries,
} from '../core/types.ts'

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
  /** Utilisateurs : inscrits, en liste d'attente, exceptions de fonctionnalités. Absent : API plus ancienne. */
  users?: { total: number; waitlist: number; overrides: number }
  /** « Notre vision » : réseaux de la feuille de route, dont ceux affichés sur /vision. Absent : API plus ancienne. */
  vision?: { total: number; public: number }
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

// Tickets (02/12/2026) : historique, commentaires et fichiers joints d'une story. Deux auteurs : une personne (session
// superadmin, « human ») ou Claude par le jeton de service (« service », mêmes routes sous /api/cm/routine/user-stories).
export type StoryEventKind = 'created' | 'status' | 'edited' | 'priority' | 'comment' | 'media' | 'deleted'
/** Auteur d'un changement. `label` : nom de la personne, ou « Claude (jeton de service · <client>) ». */
export interface StoryActor { kind: 'human' | 'service' | null; client: string | null; user_id: number | null; name: string | null; label: string }
/** Un changement. `field` : champ modifié (title, story, details, area, status, priority), « comment », ou
 *  « added »/« removed » pour un fichier. Story supprimée : `story_id` null, `story_ref` garde son numéro. */
export interface StoryEvent {
  id: number; story_id: number | null; story_ref: number; story_title: string | null; kind: StoryEventKind
  field: string | null; old_value: string | null; new_value: string | null; actor: StoryActor; created_at: string
}
export interface StoryComment { id: number; story_id: number; body: string; author: StoryActor; created_at: string; edited_at: string | null }
export type StoryMediaKind = 'image' | 'svg' | 'pdf' | 'mermaid' | 'file'
/** Fichier joint ; `url` : lecture réservée aux superadmins (jamais publique). */
export interface StoryMedia {
  id: number; story_id: number; comment_id: number | null; filename: string; content_type: string; kind: StoryMediaKind
  size: number; caption: string | null; uploaded_by: StoryActor; url: string; created_at: string
}
/** Story, ses commentaires, ses fichiers et son historique (chacun du plus ancien au plus récent). */
export interface UserStoryDetail extends UserStory { comments: StoryComment[]; media: StoryMedia[]; history: StoryEvent[] }
export interface StoryHistoryQuery { since?: string; story_id?: number; after_id?: number; before_id?: number; limit?: number }

export const getUserStory = (id: number) => call<UserStoryDetail>(`/api/cm/admin/user-stories/${id}`)
/** Fil des changements, rendu le plus récent d'abord ; `after_id` / `since` : les `limit` PREMIERS après le curseur
 *  (page pleine = il en reste : redemander après le plus grand `id`). */
export function getStoryHistory(qy: StoryHistoryQuery = {}) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(qy)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const qs = p.toString()
  return call<StoryEvent[]>(`/api/cm/admin/user-stories/history${qs ? `?${qs}` : ''}`)
}
export const addStoryComment = (id: number, body: string) => send<StoryComment>('POST', `/api/cm/admin/user-stories/${id}/comments`, { body })
export function uploadStoryMedia(id: number, file: File, opts: { caption?: string | null; comment_id?: number | null } = {}) {
  const body = new FormData()
  body.append('file', file, file.name)
  if (opts.caption?.trim()) body.append('caption', opts.caption.trim())
  if (opts.comment_id) body.append('comment_id', String(opts.comment_id))
  return call<StoryMedia>(`/api/cm/admin/user-stories/${id}/media`, { method: 'POST', body })
}
export const deleteStoryMedia = (id: number, mediaId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/user-stories/${id}/media/${mediaId}`)
/** Contenu d'un fichier joint (session superadmin) : affiché par une adresse blob:, jamais par son adresse d'API. */
export async function fetchStoryMedia(url: string): Promise<Blob> {
  let res: Response
  try {
    res = await fetch(url, { credentials: 'same-origin', headers: { 'X-Chapote-App': 'cm', 'X-Chapote-Lang': getLang() } })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) {
    let message = t('Erreur {status}', { status: res.status })
    try { const d = (await res.json())?.detail; if (typeof d === 'string') message = d } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message)
  }
  return res.blob()
}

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

// ---------- Utilisateurs et fonctionnalités (/admin/utilisateurs) ----------
/** App du lanceur à laquelle appartient une fonctionnalité. */
export type AppKey = 'content' | 'community' | 'clip' | 'chain'
/** Une fonctionnalité du registre (api : services/cm_features.py). `default` : réglage global choisi dans la page
 *  (null = règle automatique `auto`). `kind` : `access` ouvre l'app elle-même. Brique de Chain (`brick.<clé>`) :
 *  `group` = fournisseur, textes anglais. */
export interface AdminFeature {
  key: string; label: string; description: string; auto: string; default: boolean | null
  users_on: number; users_off: number
  app?: AppKey; kind?: 'access' | 'feature'
  group?: string; label_en?: string | null; description_en?: string | null
}
export type FeatureSource = 'user' | 'default' | 'auto' | 'plan'
/** État d'une fonctionnalité pour une personne : `on` = ce qui s'applique ; `override` = son exception (null : aucune). */
export interface FeatureState { on: boolean; source: FeatureSource; override: boolean | null; note: string | null }
/** Adhésion à cm : membre (accès), liste d'attente ou refusée ; rôle membre, admin de cm ou service. */
export type MemberStatus = 'active' | 'waitlist' | 'blocked'
export type MemberRole = 'member' | 'admin' | 'service'
/** Une personne de cm (un compte Chapote, une adhésion par app). `is_superadmin` : admin de CM (plus celui de
 *  chapote.fr) ; `owner` : propriétaire de la plateforme, admin de chaque app, rien ne se change ; `status` : null
 *  sans adhésion. `overrides` : exceptions de fonctionnalités plus règles de quota personnelles. */
export interface AdminUser {
  id: number; email: string; name: string; avatar_url: string | null; created_at: string; last_login: string | null
  is_active: boolean; is_superadmin: boolean; is_staff: boolean; cm_access: 'beta' | 'actif' | null
  access: 'ok' | 'waitlist' | 'maintenance'; waitlist: boolean; features: Record<string, FeatureState>
  owner?: boolean; role?: MemberRole; status?: MemberStatus | null
  accounts?: { count: number; platforms: string[] }; overrides?: number; mcp_enabled?: boolean
}
/** `admin` : admins de CM ; `all` : les membres (accès donné). */
export type UsersFilter = 'all' | 'admin' | 'waitlist' | 'blocked' | 'beta' | 'override'
export type UsersSort = 'joined' | 'seen' | 'name'
export interface AdminUsers {
  total: number; offset: number; limit: number; items: AdminUser[]; features: AdminFeature[]
  /** Briques de Chain réglables comme des fonctionnalités. */
  bricks?: AdminFeature[]
  /** Membres, en liste d'attente, personnes avec exception. */
  counts?: { total: number; waitlist: number; overrides: number }
}
export interface UsersQuery { q?: string; filter?: UsersFilter; app?: AppKey | null; sort?: UsersSort; offset?: number }
/** `mcp_default` : « MCP par défaut » de chaque clé (null : suit l'app ; absent : serveur sans canal mcp). */
export const getAdminFeatures = () =>
  call<{ features: AdminFeature[]; mcp_default?: Record<string, boolean | null> }>('/api/cm/admin/features')
export const setFeatureDefault = (key: string, value: boolean | null) =>
  send<AdminFeature>('PUT', `/api/cm/admin/features/${encodeURIComponent(key)}`, { default: value })
/** Rend la fonctionnalité vue du canal mcp (`default` : son « MCP par défaut »). */
export const setFeatureMcpDefault = (key: string, value: boolean | null) =>
  send<AdminFeature>('PUT', adminFeaturePath(key, 'mcp'), { default: value })
export function getAdminUsers(p: UsersQuery = {}) {
  const qs = new URLSearchParams()
  if (p.q) qs.set('q', p.q)
  if (p.filter && p.filter !== 'all') qs.set('filter', p.filter)
  if (p.app) qs.set('app', p.app)
  if (p.sort && p.sort !== 'joined') qs.set('sort', p.sort)
  if (p.offset) qs.set('offset', String(p.offset))
  const s = qs.toString()
  return call<AdminUsers>(`/api/cm/admin/users${s ? `?${s}` : ''}`)
}
export const setUserFeature = (userId: number, key: string, enabled: boolean | null, note?: string | null) =>
  send<AdminUser>('PUT', `/api/cm/admin/users/${userId}/features/${encodeURIComponent(key)}`,
    note === undefined ? { enabled } : { enabled, note })
/** Exception mcp de la personne ; ne touche jamais le réglage de l'app. `note` absente : note gardée. */
export const setUserMcpFeature = (userId: number, key: string, enabled: boolean | null, note?: string | null) =>
  send<AdminUser>('PUT', adminUserFeaturePath(userId, key, 'mcp'), note === undefined ? { enabled } : { enabled, note })
/** « MCP disponible » de la personne ; rend son profil. */
export const setUserMcp = (userId: number, enabled: boolean) => send<AdminProfile>('PUT', adminUserMcpPath(userId), { enabled })
/** Interrupteur global du MCP. `note` absente ou vide : effacée. 409 (message en clair) : allumage refusé. */
export const getAdminMcp = () => call<McpGlobal>(ADMIN_MCP_PATH)
export const setAdminMcp = (enabled: boolean, note: string | null) =>
  send<McpGlobal>('PUT', ADMIN_MCP_PATH, note ? { enabled, note } : { enabled })
/** Adhésion à cm d'une personne : `status` active (accès), waitlist (retour en liste d'attente) ou blocked (refusée) ;
 *  `role` member ou admin. 409 (message en clair) : propriétaire de la plateforme, ou son propre rôle d'admin. */
export const setUserMembership = (userId: number, body: { status?: MemberStatus; role?: Exclude<MemberRole, 'service'> }) =>
  send<AdminUser>('PUT', `/api/cm/admin/users/${userId}/membership`, body)

// ---------- Profil d'une personne et quotas (/admin/utilisateurs/<id>, /admin/quotas) ----------
/** Fonctionnalité telle que le profil la montre : son état pour la personne et le réglage global (`default`) ;
 *  `mcp` : son état au canal mcp (absent : serveur sans canal mcp). */
export interface ProfileFeature extends FeatureState {
  key: string; label: string; description: string; kind: 'access' | 'feature'; auto: string; default: boolean | null
  group?: string; label_en?: string | null; description_en?: string | null; mcp?: McpFeatureState
}
/** Une app : son accès (null si l'app n'en a pas) et ses fonctionnalités (briques comprises pour Chain). */
export interface ProfileApp { app: AppKey; access: ProfileFeature | null; features: ProfileFeature[] }
/** Règle de quota : nombre de publications par compte et par 24 h glissantes ; `*` vise toutes les plateformes ou
 *  toutes les natures. `max_posts` null efface la règle (écriture seulement). */
export interface QuotaRule { platform: string; kind: string; max_posts: number | null; updated_at?: string | null }
/** Quota d'un compte pour une nature. `used` : ce que compte la règle (toutes natures si elle vise `*`) ;
 *  `limit` null = sans limite, 0 = bloqué ; `personal` : la règle personnelle exacte de cette nature. */
export interface QuotaUsage {
  kind: string; used: number; used_kind: number; limit: number | null; source: 'personal' | 'global' | null
  rule: { platform: string; kind: string } | null; personal: number | null; ratio: number | null
}
export interface QuotaAccount {
  platform: Platform; id: number; name: string; slug: string; avatar_url: string | null; connected_at: string | null
  owner: { id: number; name: string; email: string } | null; personal_rules: boolean
  kinds: QuotaUsage[]; max_ratio: number | null
}
export interface AdminProfile extends Omit<AdminUser, 'accounts'> {
  apps: ProfileApp[]; accounts: QuotaAccount[]; quota_rules: QuotaRule[]; mcp?: McpAccess
}
/** Limite propre à la plateforme : `per` space = par espace, checked_on_send = vérifiée par la plateforme à l'envoi. */
export interface KnownLimit { max: number | null; per: 'space' | 'checked_on_send' }
export interface QuotaPlatform { platform: Platform; label: string; kinds: string[]; known_limit: KnownLimit | null }
export interface QuotaSettings {
  kinds: string[]; platforms: QuotaPlatform[]; cm_daily_posts: { max: number; per: 'space' }
  rules: QuotaRule[]; personal_rules: (QuotaRule & { user: { id: number; name: string; email: string } | null })[]
}
export interface AdminQuotas extends QuotaSettings {
  accounts: { total: number; offset: number; limit: number; items: QuotaAccount[] }
}
export interface QuotasQuery { q?: string; platform?: string | null; near?: boolean; personal?: boolean; offset?: number }

export const getUserProfile = (userId: number) => call<AdminProfile>(`/api/cm/admin/users/${userId}`)
/** Réseaux d'une personne : accès, natures et quotas (section « Réseaux » du profil). */
export const getUserNetworks = (userId: number) => call<AdminNetwork[]>(adminUserPlatformsPath(userId))
/** 422 (message en clair) : règle invalide, rien n'est écrit. */
export const setUserQuotas = (userId: number, rules: QuotaRule[]) =>
  send<AdminProfile>('PUT', `/api/cm/admin/users/${userId}/quotas`, { rules })
export function getAdminQuotas(p: QuotasQuery = {}) {
  const qs = new URLSearchParams()
  if (p.q) qs.set('q', p.q)
  if (p.platform) qs.set('platform', p.platform)
  if (p.near) qs.set('near', '1')
  if (p.personal) qs.set('personal', '1')
  if (p.offset) qs.set('offset', String(p.offset))
  const s = qs.toString()
  return call<AdminQuotas>(`/api/cm/admin/quotas${s ? `?${s}` : ''}`)
}
export const setGlobalQuotas = (rules: QuotaRule[]) => send<QuotaSettings>('PUT', '/api/cm/admin/quotas', { rules })

// ---------- Stockage des médias (/admin/quotas, profil d'une personne) ----------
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
/** `quota_bytes` 0 : sans limite ; 404 compte inconnu. */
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
export function getStorageMonthly(p: { months?: number; user_id?: number } = {}) {
  const qs = new URLSearchParams()
  if (p.months) qs.set('months', String(p.months))
  if (p.user_id) qs.set('user_id', String(p.user_id))
  const s = qs.toString()
  return call<AdminStorageMonthly>(`/api/cm/admin/storage/monthly${s ? `?${s}` : ''}`)
}

// ---------- « Notre vision » : feuille de route des réseaux ----------
/** Lignes publiques (sans compte) : la page /vision les affiche à la place de son contenu de repli. */
export const getVision = () => call<VisionPublique>('/api/cm/vision')
/** Champs modifiables d'une ligne (`position` : rang voulu, à la création seulement ; ensuite le rang se change par l'ordre). */
export type VisionFields = Partial<Omit<LigneVisionAdmin, 'id' | 'position' | 'created_at' | 'updated_at' | 'updated_by'>> & { position?: number }
export const getAdminVision = () => call<LigneVisionAdmin[]>('/api/cm/admin/vision')
export const createAdminVision = (fields: VisionFields) => send<LigneVisionAdmin>('POST', '/api/cm/admin/vision', fields)
export const updateAdminVision = (id: number, fields: VisionFields) => send<LigneVisionAdmin>('PATCH', `/api/cm/admin/vision/${id}`, fields)
/** Nouvel ordre complet (chaque ligne une seule fois) ; rend la liste renumérotée. */
export const orderAdminVision = (ids: number[]) => send<LigneVisionAdmin[]>('PUT', '/api/cm/admin/vision/order', { ids })
export const deleteAdminVision = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/vision/${id}`)
