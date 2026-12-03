import { getLang, t } from './i18n'
import { isAuthFlow } from './securite-logic'
import { webClient } from './version'
// Appels à l'API, sur la même origine (cm.chapote.fr) : /api/cm/... (planning, chiffres,
// Instagram), /api/tiktok/... et /api/youtube/... (comptes, options du créateur), /api/auth/...
// (compte partagé avec chapote.fr). Le cookie de session est posé par l'API (httpOnly).

// Types communs au site et à l'app : module partagé (src/core, copie de shared/cm-core).
import type { AccountStatus, CmRole, CommentStatus, GroupColor, Platform, Retention, Rights, StorageState, TargetStatus } from './core/types.ts'
import { META_PLATFORMS, PLATFORM_IDS, PLATFORM_LABEL, type PostKind, type StatMetric } from './core/platforms.ts'
// Socle des appels (erreur, lecture des erreurs, pages, périmètre, en-têtes) : commun avec l'app (core/api-base.ts).
import {
  ALL, APP_ID, ApiError, apiErrorOf, apiHeaders, jsonInit, scopeQuery, type ListOpts, type Order, type Page, type Scope, type ScopeArg,
  type Transport,
} from './core/api-base.ts'
import { coverPath, groupAvatarPath, partPath } from './core/api-paths.ts'
// Types et appels par domaine (publications, chiffres, comptes, groupes, bibliothèque, Drive, assistant, partage,
// boîte de réception, compte et sécurité, lancement, application) : communs avec l'app (core/api-*.ts), branchés plus
// bas sur le transport du site.
import { accountsCalls, type Account, type Capabilities, type Creator, type CreatorInfo, type Transfer } from './core/api-accounts.ts'
import { assistantCalls, type AiAccount, type AiConsent, type AiKind, type AiPublic, type AiSource, type AiStatus } from './core/api-assistant.ts'
import { driveCalls, type DriveArchive, type Storage, type StorageItem, type Storages } from './core/api-drive.ts'
import { groupsCalls, type Group, type GroupAddResult, type GroupAddStatus } from './core/api-groups.ts'
import {
  libraryCalls, type Analysis, type Asset, type AssetState, type DatePattern, type FolderView, type Identities, type Proposal, type Recipe,
  type RecipeExample, type Source,
} from './core/api-library.ts'
import { planningCalls, type Calendar, type CalendarDay, type CalendarItem, type Post, type RemovedOnline, type Target } from './core/api-planning.ts'
import {
  statsCalls, type AccountStats, type DetailedStats, type Funnel, type FunnelRow, type GroupStats, type Overview, type PlatformStats, type SeriesPoint,
  type SeriesValues, type SheetVideo, type Stats, type StatRow, type Video, type VideoSheet,
} from './core/api-stats.ts'
import { appCalls, type Config, type LegalKind, type NewsItem, type PendingLegal, type Profile, type Space } from './core/api-app.ts'
import {
  authCalls, GOOGLE_LOGIN_PATH, LOGIN_PATH, loginBody, LOGOUT_ALL_PATH, LOGOUT_PATH, REGISTER_PATH, registerBody, type Me, type Membership, type Passkey,
  type TwoFAChallenge, type TwoFAStatus,
} from './core/api-auth.ts'
import {
  inboxCalls, type AgentFilter, type Comment, type Conversation, type DmMessage, type DmPlatform, type FlagFilter, type InboxAccount, type InboxVideo,
  type KeywordMatch, type KeywordPreview, type KeywordRule, type KeywordRuleIn, type KeywordSend, type RefKey,
} from './core/api-inbox.ts'
import {
  launchCalls, type BetaAccounts, type BetaEntry, type BetaForm, type BetaNet, type BetaNetwork, type BetaPrice, type BetaRole, type BetaSave,
  type BetaScreen, type BetaTiming, type LaunchAccess, type LaunchMe, type LaunchStatus,
} from './core/api-launch.ts'
import { groupShareCalls, invitationCalls, type GroupShare, type Invitation } from './core/api-sharing.ts'
import { APPLE_LOGIN_PATH, appleLoginBody, type AppleConfig } from './core/sso.ts'
export type { AccountStatus, CmRole, CommentStatus, GroupColor, Platform, PostKind, Retention, Rights, StorageState }
/** Les plateformes, dans l'ordre du registre commun (core/platforms.ts). */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
/** Noms affichés (« TikTok »), non traduits ; plateformes de Meta : registre commun (core/platforms.ts). */
export { META_PLATFORMS, PLATFORM_LABEL }
// Droits d'auteur (libellés, avertissement, risque) et couleurs de groupe : communs avec l'app.
export { RIGHTS_LABEL, RIGHTS_WARNING, isRisky } from './core/rights.ts'
export { GROUP_COLORS } from './core/groups.ts'
export { ALL, ApiError, scopeQuery }
export type { ListOpts, Order, Page, Scope, ScopeArg }
export type {
  Account, AccountStats, AiAccount, AiConsent, AiKind, AiPublic, AiSource, AiStatus, Analysis, Asset, AssetState, Calendar, CalendarDay, CalendarItem,
  Capabilities, Creator, CreatorInfo, DatePattern, DetailedStats, DriveArchive, FolderView, Funnel, FunnelRow, Group, GroupAddResult, GroupAddStatus,
  GroupStats, Identities, Overview, PlatformStats, Post, Proposal, Recipe, RecipeExample, RemovedOnline, SeriesPoint, SeriesValues, SheetVideo,
  Source, StatRow, Stats, Storage, StorageItem, Storages, Target, Transfer, Video, VideoSheet,
}
export type {
  AgentFilter, BetaAccounts, BetaEntry, BetaForm, BetaNet, BetaNetwork, BetaPrice, BetaRole, BetaSave, BetaScreen, BetaTiming, Comment, Config,
  Conversation, DmMessage, DmPlatform, FlagFilter, GroupShare, InboxAccount, InboxVideo, Invitation, KeywordMatch, KeywordPreview, KeywordRule,
  KeywordRuleIn, KeywordSend, LaunchAccess, LaunchMe, LaunchStatus, LegalKind, Me, Membership, NewsItem, Passkey, PendingLegal, Profile, RefKey, Space,
  TwoFAChallenge, TwoFAStatus,
}
export { DM_DEFAULT, seenId } from './core/api-inbox.ts'
export type { CommentAgent, RefKind } from './core/references.ts'

/** État d'une cible : type commun (core/types.ts), réexporté pour les importeurs existants. */
export type { TargetStatus }

/** Chiffre relevé : même union que le registre commun (core/platforms.ts). */
export type Metric = StatMetric

// Session perdue en cours d'usage (expirée, ou déconnectée depuis un autre appareil) : tout appel répond 401.
// La session (session.tsx) est prévenue une fois et renvoie vers la connexion, qui ramène ensuite à la page.
// Pas pendant les étapes de connexion : un 401 y veut dire « mauvais mot de passe ou code ».
let sessionLost: (() => void) | null = null
export const onSessionLost = (fn: (() => void) | null) => { sessionLost = fn }

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  return (await callRaw<T>(path, init)).body
}

export async function callRaw<T>(path: string, init?: RequestInit): Promise<{ body: T; res: Response }> {
  let res: Response
  try {
    res = await fetch(path, {
      ...init,
      credentials: 'same-origin',
      // Fichiers (FormData) : le navigateur pose lui-même l'en-tête multipart et sa limite.
      headers: { ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...webHeaders(), ...(init?.headers || {}) },
    })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401 && !isAuthFlow(path)) sessionLost?.()
  if (!res.ok) {
    // Bêta privée ou maintenance (services/cm_launch.py) : la session relit l'état et affiche la bonne page.
    const access = res.headers.get('X-Cm-Access')
    if (access && typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('cm-access', { detail: access }))
    // Lecture commune avec l'app (core/api-base.ts) : message du serveur, sinon un repli traduit (429, 5xx…).
    let body: unknown = null
    try { body = await res.json() } catch { /* corps non JSON */ }
    const { message, data } = apiErrorOf(res.status, body, t)
    throw new ApiError(res.status, message, data)
  }
  return { body: await res.json() as T, res }
}

/** Appel qui rend une page de résultats et le curseur de la suivante (en-tête X-Next-Cursor). */
export async function callPage<T>(path: string): Promise<Page<T>> {
  const { body, res } = await callRaw<T[]>(path)
  return { items: body, next: res.headers.get('X-Next-Cursor') }
}
// Transport du site pour les appels communs (core/api-*.ts) ; `satisfies` vérifie à la compilation que call et
// callPage ont la forme commune des clients (core/api-base.ts → Transport).
const transport = { call, callPage } satisfies Transport

/** Appel avec un corps JSON (le seul `send` du site : les modules de ./api/ l'importent d'ici). */
export const send = <T>(method: string, path: string, body?: unknown) => call<T>(path, jsonInit(method, body))
/** En-têtes du site (client « cm », langue affichée) pour les appels faits sans call (fetch direct). */
export const webHeaders = () => apiHeaders(getLang(), APP_ID.web)
/** Paramètres du périmètre (espace, groupe, compte ou vue combinée) et autres : scopeQuery (core/api-base.ts). */
const q = scopeQuery

// Appels communs avec l'app (mêmes chemins, mêmes corps : core/api-*.ts et leurs tests), sous leurs noms d'avant.
export const {
  getPosts, getCalendar, getPost, createPost, submitPost, deletePost, patchTarget, publishNow, cancelTarget, removePublished, removeVideo,
  getDrafts, getDraftCount, holdPost, scheduleDraft, retryTarget, markPublished, publishedByHand, fixLink, resendDraft, patchPost,
} = planningCalls(transport)
export const { getOverview, getVideos, getVideosPage, getStats, getVideoSheet } = statsCalls(transport)
export const {
  getAccounts, syncAccount, setYoutubeAccount, startOAuth, exchangeOAuth, addRoutineAccount, disconnect, creatorInfo,
  transferAccount, getTransfers, acceptTransfer, declineTransfer, cancelTransfer, getCapabilities,
} = accountsCalls(transport)
export const { getGroups, createGroup, updateGroup, deleteGroup, addAccountsToGroup } = groupsCalls(transport)
export const {
  getRobot, getSources, addSource, patchSource, scanSource, removeSource, getFolders, getAssetsPage, getAsset, patchAsset,
  analyzeSource, previewRecipe, saveRecipe, getProposalsPage, getProposalCount, getProposal, archiveProposals, dismissProposal, launchProposal,
  getIdentities, addIdentity, removeIdentity,
} = libraryCalls(transport)
export const {
  getDriveArchive, startDriveOAuth, exchangeDriveOAuth, disconnectDriveArchive, getStorage, putStorage, getStorages, addStorage, patchStorage,
  removeStorage,
} = driveCalls(transport)
export const { getAiPublic, getAiStatus, putAiConsent, putAiPermissions, eraseAiConversations } = assistantCalls(transport)
export const { getMe, saveName, changePassword, forgotPassword, deleteAccount, get2fa } = authCalls(transport)
export const {
  getUnread, markMessagesSeen, getCommentThread, getInboxAccounts, getCommentsPage, getInboxVideos, markCommentsRead, syncInbox, commentAction,
  getKeyword, getRulePeople, getKeywordPreview, getKeywordRules, createKeywordRule, updateKeywordRule, deleteKeywordRule, getKeywordTargets,
  getKeywordSends, getReferences, createReference, updateReference, deleteReference, getConversations, getConversation, waitDm, sendDm,
} = inboxCalls(transport)
// Partages d'un groupe et invitations reçues (page Partage : ./api/partage.ts).
export const { getGroupShares, addGroupShare, removeGroupShare } = groupShareCalls(transport)
export const { getInvitations, acceptInvitation, declineInvitation, requestEmailVerification } = invitationCalls(transport)
export const { getLaunchStatus, getLaunchMe, saveBetaForm, leaveWaitlist } = launchCalls(transport, getLang)
// Configuration, tiroirs, version de l'API, textes légaux, « Quoi de neuf » (nouveautés du site), avis (la version du
// site part avec : version.ts), préférences du compte.
export const {
  getConfig, getSpaces, getApiVersion, getLegalPending, acceptLegal, getNews, getNewsUnseen, markNewsSeen, sendGeneralFeedback, getProfile,
  patchAppearance,
} = appCalls(transport, { newsPlatform: 'web', client: webClient })

// Lancement (bêta privée, liste d'attente, maintenance) : core/api-launch.ts ; ici le chrono et l'administration.
export interface BetaRow extends BetaEntry {
  user_id: number; email: string; name: string; cm_access: 'beta' | 'actif' | null
  signup_at: string | null; lang: string | null; notified_at: string | null; active_ms?: number | null
}
export interface BetaAdmin extends LaunchStatus {
  stats: {
    total: number; android: number; android_beta?: number; ios?: number; finished?: number; notify: number; beta: number; to_notify: number
    prices: Record<BetaPrice, number>; steps?: number[]
    timing?: {
      steps: Record<BetaScreen, { median_ms: number | null; first_ms: number | null; n: number }>
      total_median_ms: number | null; finished: number; backs_avg: number | null
    }
  }
  rows: BetaRow[]; play_test_url: string | null
}
/** Le chrono seul. `keepalive` : part même si l'onglet se ferme (envoyé quand la page se cache). */
export const sendTiming = (tm: BetaTiming, keepalive = false) =>
  fetch('/api/cm/launch/me/timing', {
    method: 'POST', keepalive, credentials: 'same-origin', body: JSON.stringify(tm),
    headers: { 'Content-Type': 'application/json', ...webHeaders() },
  }).then(() => undefined, () => undefined)
export const getBetaAdmin = (p: { q?: string; only?: 'android' | 'waiting' | 'beta' } = {}) => {
  const u = new URLSearchParams()
  if (p.q) u.set('q', p.q)
  if (p.only) u.set('only', p.only)
  const s = u.toString()
  return call<BetaAdmin>(`/api/cm/launch/admin${s ? `?${s}` : ''}`)
}
export const setBetaAccess = (userId: number, access: 'beta' | 'actif' | null, email = true) =>
  send<{ user_id: number; cm_access: string | null }>('POST', `/api/cm/launch/admin/${userId}/access`, { access, email })
export const notifyOpening = () => send<{ sent: number }>('POST', '/api/cm/launch/admin/notify-open')

/** « Donner mon avis » sans compte : formulaire public (anti-robot Turnstile). */
export const getContactConfig = () => send<{ enabled: boolean; turnstile_site_key: string | null }>('GET', '/api/cm/mobile/contact-config')
export const sendContact = (body: { name: string; email: string; message: string; website: string; elapsed_ms: number; turnstile_token: string | null }) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/contact', { ...body, client: webClient() })

// Connexion (chemins et corps communs avec l'app : core/api-auth.ts ; le cookie de session est posé par l'API).
export const login = (email: string, password: string) => send<Me | TwoFAChallenge>('POST', LOGIN_PATH, loginBody(email, password))
export const register = (name: string, email: string, password: string) => send<Me>('POST', REGISTER_PATH, registerBody(name, email, password))
export const googleLogin = (credential: string) => send<Me | TwoFAChallenge>('POST', GOOGLE_LOGIN_PATH, { credential })
/** « Se connecter avec Apple » : jeton d'Apple, nonce brut, nom donné à la 1re autorisation, code d'autorisation
 *  (révocation à la suppression du compte) : core/sso.ts. */
export const appleLogin = (idToken: string, rawNonce: string, name?: string | null, code?: string | null) =>
  send<Me | TwoFAChallenge>('POST', APPLE_LOGIN_PATH, appleLoginBody(idToken, rawNonce, name, code))
export const logout = () => send<{ ok: boolean }>('POST', LOGOUT_PATH, {})
/** Se déconnecter de partout : la session de ce site et celles de ce navigateur sur les autres apps Chapote
 *  (chapote.fr, music, emails). `closed` : nombre de sessions fermées. */
export const logoutAll = () => send<{ ok: boolean; closed: number }>('POST', LOGOUT_ALL_PATH, {})
export const publicConfig = () => call<{ google_client_id: string | null; app_url: string } & AppleConfig>('/api/cm/public-config')

/** Import d'exports TikTok Studio (site seul ; FunnelRow, Funnel : core/api-stats.ts). */
export interface ExportImport {
  sheets: { file: string; kind: 'overview' | 'followers' | 'viewers' | 'content'; label: string; rows: number }[]
  ignored: string[]; first_day: string | null; last_day: string | null; days: number; snapshots: number
  videos: number; videos_kept: number; account: Account
}
export const getFunnel = (s: ScopeArg, days: number) => call<Funnel>(`/api/cm/stats/funnel${q(s, { days })}`)
/** Exports TikTok Studio (.zip tels quels, .xlsx ou .csv) d'un compte TikTok. */
export function importTikTokExport(org: number | null, accountId: number, files: File[]) {
  const body = new FormData()
  for (const f of files) body.append('files', f, f.name)
  return call<ExportImport>(`/api/cm/accounts/tiktok/${accountId}/export${q(org)}`, { method: 'POST', body })
}

// Groupes de comptes (liste, création, ajout en lot : core/api-groups.ts)
/** Envoie la photo d'un groupe (corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus) ; le groupe revient avec sa
 *  nouvelle `avatar_url` (GET /api/cm/groups/{id}/avatar, même contrôle d'accès que le groupe). */
export const uploadGroupAvatar = (id: number, file: File) =>
  call<Group>(groupAvatarPath(id), { method: 'PUT', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' } })

/** Couverture personnalisée (JPEG ou PNG, 8 Mo max), utilisée pour Instagram. */
export async function putCover(postId: number, image: File): Promise<void> {
  const res = await fetch(coverPath(postId), {
    method: 'PUT', body: image, credentials: 'same-origin',
    headers: { 'Content-Type': image.type || 'application/octet-stream', ...webHeaders() },
  })
  if (!res.ok) {
    let msg = t('Couverture refusée ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') msg = b.detail } catch { /* corps non JSON */ }
    throw new ApiError(res.status, msg)
  }
}

/** `item` : élément d'un carrousel (PUT /posts/{id}/items/{item}/parts/{n}). */
export async function putPart(postId: number, index: number, bytes: Blob, item?: number): Promise<void> {
  const path = partPath(postId, index, item)
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await fetch(path, {
        method: 'PUT', body: bytes, credentials: 'same-origin',
        headers: { 'Content-Type': 'application/octet-stream', ...webHeaders() },
      })
    } catch {
      if (attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.ok) return
    if (res.status >= 500 && attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') message = b.detail } catch { /* */ }
    throw new ApiError(res.status, message)
  }
}

// Connexion des comptes
// startOAuth, exchangeOAuth (pas pour une plateforme à choix de Pages : voir exchangeFacebook) : core/api-accounts.ts.
export interface FacebookPageChoice {
  id: string; name: string; username: string | null; category: string | null; picture_url: string | null
  tasks: string[]; can_publish: boolean; connected: boolean; account_id: number | null
}
export interface FacebookRefused { id: string; name: string | null; message: string; code?: string }
export const exchangeFacebook = (code: string, state: string) =>
  send<{ selection: string; pages: FacebookPageChoice[]; missing_scopes: string[] }>('POST', '/api/cm/facebook/oauth/exchange', { code, state })
export const connectFacebookPages = (selection: string, page_ids: string[]) =>
  send<{ accounts: Account[]; refused: FacebookRefused[]; org_id: number | null }>('POST', '/api/cm/facebook/pages/connect', { selection, page_ids })

// Boîte de réception (commentaires, mot-clé, références, messages Instagram et Messenger) : core/api-inbox.ts.
/** Le compteur de l'onglet Commentaires (Layout) se relit tout de suite : après « Lu », une réponse… */
export const UNREAD_EVENT = 'cm-unread'
export const refreshUnread = () => { if (typeof window !== 'undefined') window.dispatchEvent(new Event(UNREAD_EVENT)) }

// Fiche vidéo (la même vidéo sur chaque plateforme)
/** Analytics YouTube d'une vidéo de nos chaînes (rétention, durée moyenne regardée, sources) : youtube-analytics.ts. */
export const getVideoAnalytics = (id: number, refresh = false) =>
  call<import('./youtube-analytics.ts').VideoAnalytics>(`/api/cm/videos/${id}/analytics${refresh ? '?refresh=true' : ''}`)

// Partage par groupe, invitations reçues (docs/CM_ROUTINES.md §10) : core/api-sharing.ts. Mon compte (même compte que
// chapote.fr) : nom, mot de passe, état de la vérification en deux étapes (aussi pour le sommaire des Réglages) :
// core/api-auth.ts ; sécurité et connexion (appareils, clés d'accès) : api/securite.ts.

// Cloche, notifications du navigateur et réglages des notifications : ./api/notifications.ts

// Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md) : core/api-assistant.ts (le jeton : ChapoteAssistant.tsx).