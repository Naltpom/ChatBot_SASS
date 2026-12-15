import { t } from './i18n'
// Appels à l'API, sur la même origine (cm.chapote.fr) : /api/cm/... (planning, chiffres,
// Instagram), /api/tiktok/... et /api/youtube/... (comptes, options du créateur), /api/auth/...
// (compte partagé avec chapote.fr). Le cookie de session est posé par l'API (httpOnly).

// Types communs au site et à l'app : module partagé (src/core, copie de shared/cm-core).
import type { AccountStatus, GroupColor, Platform, StorageState } from '../core/socle/types.ts'
import { withRotationBody, withRotationConsent } from '../core/socle/storage.ts'
import { oauthPath, platformDef, PLATFORM_IDS, PLATFORM_LABEL, type PostKind } from '../core/socle/platforms.ts'
import type { RefKind } from '../core/socle/references.ts'
import { launcherPrefs, type AppsPrefs } from '../core/socle/apps.ts'
import { profileAppsPath, twitchAccountsPath } from '../core/socle/api-paths.ts'
import type { TwitchAccounts } from '../core/socle/twitch.ts'
import { publishableAccounts } from '../core/socle/networks.ts'
import { type PublicConfig } from '../core/socle/sso.ts'
import { ApiError, call, callRaw, putChunk, scopeQuery, send } from './http'
import { track } from './analytics'
export { ApiError, call, callPage, callRaw, fetchFile, onSessionLost, scopeQuery, type ApiErrorData, type Page } from './http'
export type { AccountStatus, GroupColor, Platform, PostKind }
/** Les plateformes, dans l'ordre du registre commun (core/socle/platforms.ts). */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
export { PLATFORM_LABEL }

export const setYoutubeAccount = (org: number | null, id: number, body: { public_domain_only: boolean }) =>
  send<Account>('PATCH', `/api/cm/accounts/youtube/${id}${q(org)}`, body)
export type { StorageState }
export const ALL: Scope = { org: null, group: null, scope: 'all' }

/** `post_kind` / `item_count` : nature de la publication Chapote (image, texte, carrousel…) et nombre d'éléments,
 *  quand l'API les donne (absent : inconnue ; vidéo relevée hors Chapote : absent). */
import type { CmRole, Creator, CreatorInfo, GroupAddStatus, Identities, ListOpts, Order, Rights, TargetStatus, Transfer } from '../core/socle/types-accounts.ts'
export type { CmRole, Creator, CreatorInfo, GroupAddStatus, Identities, ListOpts, Order, Rights, TargetStatus, Transfer }
import type { AiAccount, AiConsent, AiKind, AiStatus } from '../core/socle/types-ai.ts'
export type { AiAccount, AiConsent, AiKind, AiStatus }
import type { CommentStatus, Conversation, DmMessage, DmPlatform } from '../core/socle/types-inbox.ts'
export type { CommentStatus, Conversation, DmMessage, DmPlatform }
import type { BetaAccounts, BetaPrice, BetaRole, LaunchStatus } from '../core/socle/types-launch.ts'
export type { BetaAccounts, BetaPrice, BetaRole, LaunchStatus }
import type { Analysis, Asset, AssetState, DatePattern, DriveArchive, FolderView, Recipe, RecipeExample, RemovedOnline, Retention, RotationAsk, SheetVideo, Source, Video, VideoSheet } from '../core/socle/types-library.ts'
export type { Analysis, Asset, AssetState, DatePattern, DriveArchive, FolderView, Recipe, RecipeExample, RemovedOnline, Retention, RotationAsk, SheetVideo, Source, Video, VideoSheet }
import type { TwoFAChallenge } from '../core/socle/types-security.ts'
export type { TwoFAChallenge }
import type { AccountStats, CalendarDay, DetailedStats, GroupStats, Metric, PlatformStats, StatRow } from '../core/socle/types-stats.ts'
import type { Account, Group, Me, Membership, Scope, Space, Stats, Storage } from '../core/socle/types-accounts.ts'
export type { Account, Group, Me, Membership, Scope, Space, Stats, Storage }
import type { Config } from '../core/socle/types-config.ts'
export type { Config }
import type { Comment, InboxAccount, KeywordMatch, KeywordRule, KeywordRuleIn, KeywordSend } from '../core/socle/types-inbox.ts'
export type { Comment, InboxAccount, KeywordMatch, KeywordRule, KeywordRuleIn, KeywordSend }
import type { BetaEntry, BetaForm, BetaNet, BetaNetwork, BetaScreen, BetaTiming, LaunchAccess, LaunchMe } from '../core/socle/types-launch.ts'
export type { BetaEntry, BetaForm, BetaNet, BetaNetwork, BetaScreen, BetaTiming, LaunchAccess, LaunchMe }
import type { Proposal } from '../core/socle/types-library.ts'
export type { Proposal }
import type { CalendarItem, Post, Target } from '../core/socle/types-posts.ts'
export type { CalendarItem, Post, Target }
import type { Passkey, TwoFAStatus } from '../core/socle/types-security.ts'
export type { Passkey, TwoFAStatus }
import type { Invitation } from '../core/socle/types-sharing.ts'
export type { Invitation }
import type { Overview, SeriesPoint, SeriesValues } from '../core/socle/types-stats.ts'
import type { GroupAddResult, ScopeArg } from '../core/socle/types-accounts.ts'
export type { GroupAddResult, ScopeArg }
import type { Calendar } from '../core/socle/types-posts.ts'
export type { Calendar }
export type { Overview, SeriesPoint, SeriesValues }
export type { AccountStats, CalendarDay, DetailedStats, GroupStats, Metric, PlatformStats, StatRow }
/** KPI prédictif d'une publication (GET /calendar?predictions=1 → `forecast`) : types communs du site et de l'app. */
export type { Forecast, ForecastKpi, ForecastMetric } from '../core/socle/forecast'

const q = scopeQuery

// Compte
/** Visiteur sans cookie de session : 204 plutôt que 401 (pas d'erreur dans sa console), même issue pour la session. */
export async function getMe(): Promise<Me> {
  const { body } = await callRaw<Me | null>('/api/auth/me?optional=true')
  if (!body) throw new ApiError(401, t('Authentification requise'))
  return body
}

export const getLaunchStatus = () => call<LaunchStatus>('/api/cm/launch/status')
export const getLaunchMe = () => call<LaunchMe>('/api/cm/launch/me')

export const logout = () => send<{ ok: boolean }>('POST', '/api/auth/logout', {})
/** Se déconnecter de partout : la session de ce site et celles de ce navigateur sur les autres apps Chapote
 *  (chapote.fr, music, emails). `closed` : nombre de sessions fermées. */
export const logoutAll = () => send<{ ok: boolean; closed: number }>('POST', '/api/auth/logout-all', {})
export const publicConfig = () => call<PublicConfig>('/api/cm/public-config')

// cm
export const getConfig = () => call<Config>('/api/cm/config')
export const getSpaces = () => call<Space[]>('/api/cm/spaces')
/** Préférences d'ouverture des apps, communes au site et à l'app ; `patchAppsPrefs` n'envoie que les champs changés. */
export const getAppsPrefs = () => call<unknown>(profileAppsPath()).then(launcherPrefs)
export const patchAppsPrefs = (patch: Partial<AppsPrefs>) => send<unknown>('PATCH', profileAppsPath(), patch).then(launcherPrefs)
export const getAccounts = (s: ScopeArg, opts: ListOpts = {}) => call<Account[]>(`/api/cm/accounts${q(s, { ...opts })}`).then(publishableAccounts)
export const syncAccount = (org: number | null, a: Account) => send<Account>('POST', `/api/cm/accounts/${a.platform}/${a.id}/sync${q(org)}`)
export const getPosts = (s: ScopeArg, start: Date, end: Date, opts: { q?: string; status?: 'upcoming' | 'published' | 'failed' | 'inbox' | 'action'; order?: Order; limit?: number } = {}) =>
  call<Post[]>(`/api/cm/posts${q(s, { start: start.toISOString(), end: end.toISOString(), ...opts })}`)

// Groupes de comptes
export const getGroups = (s: ScopeArg) => call<Group[]>(`/api/cm/groups${q(s)}`)

// Publications
/** Création d'une publication ; `ask` : accord demandé sur un 409 rotation_required avant de renvoyer la requête. */
export const createPost = (body: object, ask?: RotationAsk) => withRotationConsent(confirm =>
  send<{ post_id: number; part_size?: number; part_count?: number; ready?: boolean; items?: { index: number; part_count: number }[] }>('POST', '/api/cm/posts', withRotationBody(body, confirm)), ask)
export const submitPost = (id: number) => send<Post>('POST', `/api/cm/posts/${id}/submit`)
export const getDraftCount = (s: ScopeArg) => call<{ n: number }>(`/api/cm/drafts/count${q(s)}`)

/** `item` : élément d'un carrousel (PUT /posts/{id}/items/{item}/parts/{n}). */
export async function putPart(postId: number, index: number, bytes: Blob, item?: number): Promise<void> {
  await putChunk(item == null ? `/api/cm/posts/${postId}/parts/${index}` : `/api/cm/posts/${postId}/items/${item}/parts/${index}`, bytes)
}

// Connexion des comptes
export const startOAuth = (platform: Platform, org: number | null, opts: { commentsTest?: boolean } = {}) =>
  (track('compte_connexion_debut', { plateforme: platform }), send<{ authorize_url: string }>('POST', oauthPath(platform, 'start'), platformDef(platform).oauth === 'meta' ? { org_id: org }
    : { org_id: org, app: 'cm', ...(opts.commentsTest ? { comments_test: true } : {}) }))
/** Pas pour une plateforme à choix de Pages (`pagePicker`, Facebook) : son échange ne connecte rien, il rend les Pages
 *  à choisir (exchangeFacebook, `selection` valable 15 min, une fois). */
export const exchangeOAuth = (platform: Platform, code: string, state: string) =>
  connectTracked(platform, send<{ account: unknown; org_id: number | null }>('POST', oauthPath(platform, 'exchange'), { code, state }))
/** Mesure d'audience : réseau connecté, ou l'échec (statut et code seulement, jamais le message). */
export function connectTracked<T>(platform: Platform, p: Promise<T>): Promise<T> {
  return p.then(r => { track('compte_connecte', { plateforme: platform }); return r },
    e => { track('compte_connexion_echec', { plateforme: platform, statut: (e as ApiError)?.status ?? null, code: (e as ApiError)?.data?.code ?? null }); throw e })
}
export interface FacebookPageChoice {
  id: string; name: string; username: string | null; category: string | null; picture_url: string | null
  tasks: string[]; can_publish: boolean; connected: boolean; account_id: number | null
}
export interface FacebookRefused { id: string; name: string | null; message: string; code?: string }
export const exchangeFacebook = (code: string, state: string) =>
  send<{ selection: string; pages: FacebookPageChoice[]; missing_scopes: string[] }>('POST', '/api/cm/facebook/oauth/exchange', { code, state })
export const creatorInfo = (accountId: number) => call<CreatorInfo>(`/api/tiktok/accounts/${accountId}/creator-info`)

// Bibliothèque : dossiers Google Drive partagés avec le robot de Chapote, Drive d'archivage, chaînes Twitch
export const getProposalCount = (s: ScopeArg) => call<{ open: number; by_group?: Record<string, number> }>(`/api/cm/proposals/count${q(s)}`)
export const exchangeDriveOAuth = (code: string, state: string) =>
  send<DriveArchive & { org_id: number | null }>('POST', '/api/cm/drive/oauth/exchange', { code, state })
export const getTwitchAccounts = () => call<TwitchAccounts>(twitchAccountsPath())

export type { AgentAction, CommentAgent, RefKind } from '../core/socle/references.ts'
/** Compteur de l'onglet Commentaires ; `off` = réglages de notifications coupés (« messages », « instagram:9:comments »…). */
export const getUnread = (off?: string[]) =>
  call<{ comments: number; messages: number; total: number }>(`/api/cm/inbox/unread${off && off.length ? `?off=${encodeURIComponent(off.join(','))}` : ''}`)
/** Le compteur de l'onglet Commentaires (Layout) se relit tout de suite : après « Lu », une réponse… */
export const UNREAD_EVENT = 'cm-unread'

// Références des publications (docs/CM.md « Références ») : une clé du tiroir, une valeur par publication.
export interface RefKey {
  id: number; key: string; label: string; kind: RefKind; description: string | null
  /** Mots-clés dont un message cite {key} (suppression refusée tant qu'il y en a). */
  used_by_rules: number[]
  /** Publications du tiroir sans valeur. */
  missing_count: number; created_at?: string | null
}
export const getReferences = (org: number | null) => call<RefKey[]>(`/api/cm/references${q(org)}`)

export const requestEmailVerification = () => send<{ ok?: boolean }>('POST', '/api/auth/verify-email/request')
export const getInvitations = () => call<Invitation[]>('/api/cm/invitations')
export interface Capabilities { can_publish_any: boolean; accounts: { key: string; platform: Platform; id: number; org_id: number | null; role: CmRole; owner: string | null; mine: boolean }[] }
export const getCapabilities = () => call<Capabilities>('/api/cm/me/capabilities')

export const get2fa = () => call<TwoFAStatus>('/api/auth/2fa/status')

// Cloche, notifications du navigateur et réglages des notifications : ./notifications-api.ts

// Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md). 404 / enabled:false = fonction éteinte.
export interface AiPublic { enabled: boolean; provider?: string | null; policy_version?: string; retention_days?: number; min_age?: number }
export type AiSource = 'inscription' | 'profil' | 'chat' | 'mobile'
export const getAiPublic = () => call<AiPublic>('/api/cm/assistant/public')
export const putAiConsent = (change: Partial<Pick<AiConsent, 'enabled' | AiKind | 'excluded_accounts'>> & { source?: AiSource }) =>
  send<AiStatus>('PUT', '/api/cm/assistant/consent', change)
