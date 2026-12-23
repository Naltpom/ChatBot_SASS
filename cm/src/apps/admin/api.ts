// Appels de l'administration de la plateforme (superadmin, /api/cm/admin/…). Contrats : api/src/cm/apps/admin/admin/router.py ;
// « Notre vision » : api/src/cm/apps/admin/vision/router.py ; stockage des médias : api/src/cm/apps/admin/storage/router.py ;
// liste d'attente de la bêta : api/src/routers/cm_launch.py.
import { ApiError, call, putChunk, send } from '../../lib/http'
import type { LigneVisionAdmin } from '../../core/apps/accueil/landing/vision.ts'
import { ADMIN_MCP_PATH, adminFeaturePath, adminUserFeaturePath, adminUserMcpPath, type McpGlobal } from '../../core/socle/mcp-access.ts'
import { adminUserPlatformsPath, type AdminNetwork } from '../../core/socle/network-admin.ts'
import type { AdminDashboard, AdminDiffusion, AdminFeature, AdminLegal, AdminLevels, AdminNews, AdminProfile, AdminQuotas, AdminUser, AdminUsers, AppKey, DraftFields, LegalKind, MemberRole, MemberStatus, NewsFields, QuotaRule, QuotaSettings, RgpdAccount, RgpdSearch, StoryComment, StoryEvent, StoryFields, StoryMedia, UserStory, UserStoryDetail, UsersFilter, UsersSort } from '../../core/socle/types-admin.ts'
import type { AdminStorageMonthly, AdminStorageOverview, AdminStorageQuota, AdminStorageQuotaImpact, AdminStorageQuotaPage, AdminStorageSeries } from '../../core/socle/types.ts'
import type { BetaEntry, BetaPrice, BetaScreen, LaunchStatus } from '../../core/socle/types-launch.ts'
import type { NewsFile } from '../../core/socle/news.ts'
import { getLang, t } from '../../lib/i18n'
import type { Journey } from '../../lib/journeys'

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
/** Image, GIF ou vidéo d'une nouveauté, envoyé par morceaux ; `onProgress` : part envoyée, de 0 à 1. La réponse au dernier
 *  morceau est le fichier vérifié et prêt. */
export async function uploadNewsFile(file: File, onProgress: (p: number) => void): Promise<NewsFile> {
  const { id, chunk } = await send<{ id: number; chunk: number }>('POST', '/api/cm/admin/changelog/media', { filename: file.name, size: file.size })
  for (let at = 0; ; at += chunk) {
    const end = Math.min(file.size, at + chunk)
    const res = await putChunk(`/api/cm/admin/changelog/media/${id}?offset=${at}`, file.slice(at, end))
    onProgress(end / file.size)
    if (end === file.size) return await res.json() as NewsFile
  }
}
// ---------- User stories (fonctionnalités imaginées, pas encore faites) ----------
export const getUserStories = () => call<UserStory[]>('/api/cm/admin/user-stories')
export const createUserStory = (fields: StoryFields) => send<UserStory>('POST', '/api/cm/admin/user-stories', fields)
export const updateUserStory = (id: number, fields: StoryFields) => send<UserStory>('PATCH', `/api/cm/admin/user-stories/${id}`, fields)
export const deleteUserStory = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/user-stories/${id}`)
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
// RGPD (rgpd@chapote.fr) : effacer tout ce que Chapote garde sur un compte réseau (api/src/cm/apps/admin/admin/router.py).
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
/** Champs modifiables d'une ligne (`position` : rang voulu, à la création seulement ; ensuite le rang se change par l'ordre). */
export type VisionFields = Partial<Omit<LigneVisionAdmin, 'id' | 'position' | 'created_at' | 'updated_at' | 'updated_by'>> & { position?: number }
export const getAdminVision = () => call<LigneVisionAdmin[]>('/api/cm/admin/vision')
export const createAdminVision = (fields: VisionFields) => send<LigneVisionAdmin>('POST', '/api/cm/admin/vision', fields)
export const updateAdminVision = (id: number, fields: VisionFields) => send<LigneVisionAdmin>('PATCH', `/api/cm/admin/vision/${id}`, fields)
/** Nouvel ordre complet (chaque ligne une seule fois) ; rend la liste renumérotée. */
export const orderAdminVision = (ids: number[]) => send<LigneVisionAdmin[]>('PUT', '/api/cm/admin/vision/order', { ids })
export const deleteAdminVision = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/admin/vision/${id}`)

export interface StoryHistoryQuery { since?: string; story_id?: number; after_id?: number; before_id?: number; limit?: number }

export type BetaRiskLevel = 'low' | 'watch' | 'suspect'
export type BetaRiskCode = 'guard_would_reject' | 'unprotected_client' | 'no_captcha' | 'disposable_email' | 'same_subnet'
  | 'burst' | 'geo_mismatch' | 'automation_ua'
/** Relevé anti-fraude d'un compte (création du compte, ou arrivée sur la liste d'attente pour un compte plus ancien),
 *  sans l'adresse IP : préfixe tronqué seulement. `suspect` : marquage d'un superadmin (`suspect_source: 'admin'`),
 *  sinon score de 4 ou plus (`'score'`). Pays et ville : base DB-IP City Lite (CC BY 4.0), null sans base. */
export interface BetaRisk {
  level: BetaRiskLevel; score: number; reasons: { code: BetaRiskCode; points: number }[]
  suspect: boolean; suspect_source: 'admin' | 'score' | null
  kind: 'signup' | 'join'; method: 'email' | 'google' | 'apple'; app: string | null
  country: string | null; city: string | null; ip_prefix: string | null
  ua: { browser: string | null; os: string | null; device: 'app' | 'mobile' | 'tablet' | 'desktop' | null }
  langs: string[]; tz: string | null; origin: string | null; select_by: string | null; azp: string | null
  captcha: 'verified' | 'failed' | 'absent' | 'unconfigured' | null; elapsed_ms: number | null
  /** Autres comptes créés sur le même sous-réseau dans les 24 h autour de celui-ci. */
  same_subnet_24h: number
  created_at: string | null
}
export interface BetaRow extends BetaEntry {
  user_id: number; email: string; name: string; cm_access: 'beta' | 'actif' | null
  signup_at: string | null; lang: string | null; notified_at: string | null; active_ms?: number | null
  auth_source?: string; email_confirmed?: boolean
  /** null : compte sans relevé. */
  risk?: BetaRisk | null
}
export interface BetaAdmin extends LaunchStatus {
  stats: {
    total: number; android: number; android_beta?: number; ios?: number; finished?: number; notify: number; beta: number; to_notify: number
    /** Lignes de comptes non confirmés, hors des autres chiffres. */
    unconfirmed?: number
    /** Lignes marquées suspectes (superadmin ou score), confirmées ou non. */
    suspect?: number
    prices: Record<BetaPrice, number>; steps?: number[]
    timing?: {
      steps: Record<BetaScreen, { median_ms: number | null; first_ms: number | null; n: number }>
      total_median_ms: number | null; finished: number; backs_avg: number | null
    }
  }
  rows: BetaRow[]; play_test_url: string | null
}
export const getBetaAdmin = (p: { q?: string; only?: 'android' | 'waiting' | 'beta' | 'suspect' } = {}) => {
  const u = new URLSearchParams()
  if (p.q) u.set('q', p.q)
  if (p.only) u.set('only', p.only)
  const s = u.toString()
  return call<BetaAdmin>(`/api/cm/launch/admin${s ? `?${s}` : ''}`)
}
export const setBetaAccess = (userId: number, access: 'beta' | 'actif' | null, email = true) =>
  send<{ user_id: number; cm_access: string | null }>('POST', `/api/cm/launch/admin/${userId}/access`, { access, email })
/** « Suspect » / « Pas suspect » : prime sur le score. 404 `no_signals` : compte sans relevé. */
export const setBetaSuspect = (userId: number, suspect: boolean) =>
  send<{ user_id: number; risk: BetaRisk }>('POST', `/api/cm/launch/admin/${userId}/suspect`, { suspect })
/** « Retirer » : ferme le compte (purgé au ménage suivant), sans e-mail. 409 `not_removable` : le compte a autre chose
 *  que la liste d'attente (équipe, compte connecté, publication, achat, accès bêta, staff). */
export const removeBetaUser = (userId: number) =>
  send<{ user_id: number; removed: true }>('POST', `/api/cm/launch/admin/${userId}/remove`, {})
export const notifyOpening = () => send<{ sent: number }>('POST', '/api/cm/launch/admin/notify-open')

export interface JourneyFunnel {
  journeys: { journey: Journey; steps: { step: string; count: number }[]; expired: number; plan_notify?: number; accounts: number; in_progress: number }[]
  temp: { used_bytes: number; pool_bytes: number }
}
export const getJourneyFunnel = (days?: number) => call<JourneyFunnel>(`/api/cm/journeys/admin${days ? `?days=${days}` : ''}`)
