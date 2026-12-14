// Appels de l'administration de la plateforme (superadmin, /api/cm/admin/…) et de ce qu'elle publie pour tout le
// monde : textes légaux versionnés (lecture publique, acceptation) et « Quoi de neuf ». Contrats :
// api/src/routers/cm_admin.py et cm_admin_public.py ; « Notre vision » : api/src/routers/cm_vision.py ; stockage des
// médias : api/src/routers/cm_admin_storage.py.
import { ApiError, call } from '../api'
import { getLang, t } from '../lib/i18n'
import type { LigneVisionAdmin, VisionPublique } from '../core/apps/accueil/landing/vision.ts'
import { adminUserPlatformsPath, type AdminNetwork } from '../core/socle/network-admin.ts'
import { ADMIN_MCP_PATH, adminFeaturePath, adminUserFeaturePath, adminUserMcpPath, type McpGlobal } from '../core/socle/mcp-access.ts'
import type {
  AdminStorageMonthly, AdminStorageOverview, AdminStorageQuota, AdminStorageQuotaImpact, AdminStorageQuotaPage, AdminStorageSeries,
} from '../core/socle/types.ts'
import type { AdminDiffusion, AdminLevels, AdminNews, AdminNotifType, DraftFields, LegalDraft, LegalKind, MemberRole, MemberStatus, NewsFields, NewsItem, QuotaRule, QuotaUsage, RgpdAccount, RgpdArchive, RgpdSearch, StoryActor, StoryComment, StoryFields, StoryPriority, StoryStatus, UserStory, UsersFilter, UsersSort } from '../core/socle/types-admin.ts'
import type { AdminDashboard, AdminFeature, AdminQuotas, AdminUser, AdminUsers, AppKey, FeatureSource, FeatureState, KnownLimit, LegalDoc, LegalVersionRow, PendingLegal, ProfileApp, ProfileFeature, QuotaAccount, QuotaPlatform, QuotaSettings, StoryEvent, StoryEventKind, StoryMedia, StoryMediaKind } from '../core/socle/types-admin.ts'
import type { AdminLegal, AdminProfile, UserStoryDetail } from '../core/socle/types-admin.ts'
export type { AdminLegal, AdminProfile, UserStoryDetail }
export type { AdminDashboard, AdminFeature, AdminQuotas, AdminUser, AdminUsers, AppKey, FeatureSource, FeatureState, KnownLimit, LegalDoc, LegalVersionRow, PendingLegal, ProfileApp, ProfileFeature, QuotaAccount, QuotaPlatform, QuotaSettings, StoryEvent, StoryEventKind, StoryMedia, StoryMediaKind }
export type { AdminDiffusion, AdminLevels, AdminNews, AdminNotifType, DraftFields, LegalDraft, LegalKind, MemberRole, MemberStatus, NewsFields, NewsItem, QuotaRule, QuotaUsage, RgpdAccount, RgpdArchive, RgpdSearch, StoryActor, StoryComment, StoryFields, StoryPriority, StoryStatus, UserStory, UsersFilter, UsersSort }

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

/** Version en vigueur (ou la version demandée) ; null s'il n'y en a pas : la page garde son texte d'origine. */
export async function getLegal(kind: LegalKind, version?: number | null): Promise<LegalDoc | null> {
  try { return await call<LegalDoc>(`/api/cm/legal/${kind}${version ? `?version=${version}` : ''}`) }
  catch (e) { if ((e as { status?: number }).status === 404) return null; throw e }
}
export const getLegalPending = () => call<{ pending: PendingLegal[] }>('/api/cm/legal/pending')
export const acceptLegal = (ids: number[]) => send<{ pending: PendingLegal[] }>('POST', '/api/cm/legal/accept', { ids })

// ---------- Quoi de neuf ----------
export const getNews = () => call<NewsItem[]>('/api/cm/changelog?platform=web')
export const getNewsUnseen = () => call<{ unseen: number }>('/api/cm/changelog/unseen?platform=web')
export const markNewsSeen = () => send<{ ok: boolean }>('POST', '/api/cm/changelog/seen')

// ---------- Administration ----------
export type Level = 'critique' | 'important' | 'info'
export const getAdminDashboard = () => call<AdminDashboard>('/api/cm/admin')

export const getAdminLevels = () => call<AdminLevels>('/api/cm/admin/notifications')
export const setAdminLevel = (key: string, level: Level) => send<AdminLevels>('PUT', `/api/cm/admin/notifications/${key}`, { level })
export const resetAdminLevel = (key: string) => send<AdminLevels>('DELETE', `/api/cm/admin/notifications/${key}`)

export const getAdminDiffusion = () => call<AdminDiffusion[]>('/api/cm/admin/diffusion')
export const setAdminDiffusion = (platform: string, scheduled: boolean) =>
  send<AdminDiffusion[]>('PUT', `/api/cm/admin/diffusion/${platform}`, { scheduled })

export const getAdminLegal = () => call<AdminLegal[]>('/api/cm/admin/legal')
export const saveLegalDraft = (kind: LegalKind, fields: DraftFields) => send<AdminLegal[]>('PUT', `/api/cm/admin/legal/${kind}/draft`, fields)
export const deleteLegalDraft = (kind: LegalKind) => send<AdminLegal[]>('DELETE', `/api/cm/admin/legal/${kind}/draft`)
export const publishLegal = (kind: LegalKind) => send<AdminLegal[]>('POST', `/api/cm/admin/legal/${kind}/publish`)

export const getAdminNews = () => call<AdminNews[]>('/api/cm/admin/changelog')
export const createAdminNews = (fields: NewsFields) => send<AdminNews>('POST', '/api/cm/admin/changelog', fields)
export const updateAdminNews = (id: number, fields: NewsFields) => send<AdminNews>('PATCH', `/api/cm/admin/changelog/${id}`, fields)
export const deleteAdminNews = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/changelog/${id}`)

// ---------- User stories (fonctionnalités imaginées, pas encore faites) ----------
export const getUserStories = () => call<UserStory[]>('/api/cm/admin/user-stories')
export const createUserStory = (fields: StoryFields) => send<UserStory>('POST', '/api/cm/admin/user-stories', fields)
export const updateUserStory = (id: number, fields: StoryFields) => send<UserStory>('PATCH', `/api/cm/admin/user-stories/${id}`, fields)
export const deleteUserStory = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/user-stories/${id}`)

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
export const rgpdSearch = (q: string) => call<RgpdSearch>(`/api/cm/admin/rgpd?q=${encodeURIComponent(q)}`)
export const rgpdEraseAccount = (a: Pick<RgpdAccount, 'platform' | 'id'>) =>
  send<{ ok: boolean; targets_deleted: number; posts_deleted: number; archives_deleted: number }>('POST', `/api/cm/admin/rgpd/accounts/${a.platform}/${a.id}/erase`, { confirm: 'EFFACER' })
export const rgpdEraseArchive = (id: number) =>
  send<{ ok: boolean; targets_deleted: number; posts_deleted: number }>('POST', `/api/cm/admin/rgpd/archives/${id}/erase`, { confirm: 'EFFACER' })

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
