import { getLang, t } from './lib/i18n'
import { webClient } from './lib/version'
// Appels à l'API, sur la même origine (cm.chapote.fr) : /api/cm/... (planning, chiffres,
// Instagram), /api/tiktok/... et /api/youtube/... (comptes, options du créateur), /api/auth/...
// (compte partagé avec chapote.fr). Le cookie de session est posé par l'API (httpOnly).

// Types communs au site et à l'app : module partagé (src/core, copie de shared/cm-core).
import type { AccountStatus, GroupColor, Platform, RetentionDays, StorageInfo, StorageState } from './core/socle/types.ts'
import { withRotationBody, withRotationConsent } from './core/socle/storage.ts'
import { oauthPath, platformDef, PLATFORM_IDS, PLATFORM_LABEL, type PostKind } from './core/socle/platforms.ts'
import type { RefKind } from './core/socle/references.ts'
import { launcherPrefs, type AppsPrefs } from './core/socle/apps.ts'
import { profileAppsPath, twitchAccountsPath, twitchOAuthPath } from './core/socle/api-paths.ts'
import type { TwitchAccounts, TwitchExchange } from './core/socle/twitch.ts'
import { publishableAccounts } from './core/socle/networks.ts'
import { APPLE_LOGIN_PATH, appleLoginBody, ssoExtras, type PublicConfig, type SignupGuard, type SsoExtras } from './core/socle/sso.ts'
import type { AccountDeleted } from './core/apps/espace/settings/account-deletion.ts'
import { ApiError, appHeaders, call, callRaw, putChunk, scopeQuery, send } from './lib/http'
import { track } from './lib/analytics'
export { ApiError, call, callPage, callRaw, fetchFile, onSessionLost, scopeQuery, type ApiErrorData, type Page } from './lib/http'
export type { AccountStatus, GroupColor, Platform, PostKind }
/** Les plateformes, dans l'ordre du registre commun (core/socle/platforms.ts). */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
export { PLATFORM_LABEL }

export const setYoutubeAccount = (org: number | null, id: number, body: { public_domain_only: boolean }) =>
  send<Account>('PATCH', `/api/cm/accounts/youtube/${id}${q(org)}`, body)
export type { StorageState }
export const GROUP_COLORS: GroupColor[] = ['blue', 'sky', 'cyan', 'teal', 'emerald', 'green', 'lime', 'amber', 'orange', 'brown', 'red', 'rose', 'pink', 'purple', 'indigo', 'slate']
export const ALL: Scope = { org: null, group: null, scope: 'all' }

/** `post_kind` / `item_count` : nature de la publication Chapote (image, texte, carrousel…) et nombre d'éléments,
 *  quand l'API les donne (absent : inconnue ; vidéo relevée hors Chapote : absent). */
import type { CmRole, Creator, CreatorInfo, GroupAddStatus, GroupBody, Identities, ListOpts, Order, Rights, TargetStatus, Transfer } from './core/socle/types-accounts.ts'
export type { CmRole, Creator, CreatorInfo, GroupAddStatus, Identities, ListOpts, Order, Rights, TargetStatus, Transfer }
import type { AiAccount, AiConsent, AiKind, AiStatus } from './core/socle/types-ai.ts'
export type { AiAccount, AiConsent, AiKind, AiStatus }
import type { CommentStatus, Conversation, DmMessage, DmPlatform } from './core/socle/types-inbox.ts'
export type { CommentStatus, Conversation, DmMessage, DmPlatform }
import type { BetaAccounts, BetaPrice, BetaRole, LaunchStatus } from './core/socle/types-launch.ts'
export type { BetaAccounts, BetaPrice, BetaRole, LaunchStatus }
import type { Analysis, Asset, AssetState, DatePattern, DriveArchive, FolderView, Recipe, RecipeExample, RemovedOnline, Retention, RotationAsk, SheetVideo, Source, Video, VideoSheet } from './core/socle/types-library.ts'
export type { Analysis, Asset, AssetState, DatePattern, DriveArchive, FolderView, Recipe, RecipeExample, RemovedOnline, Retention, RotationAsk, SheetVideo, Source, Video, VideoSheet }
import type { TwoFAChallenge } from './core/socle/types-security.ts'
export type { TwoFAChallenge }
import type { AccountStats, CalendarDay, DetailedStats, GroupStats, Metric, PlatformStats, StatRow } from './core/socle/types-stats.ts'
import type { Account, DriveSettings, Group, Me, Membership, Scope, Space, Stats, Storage } from './core/socle/types-accounts.ts'
export type { Account, Group, Me, Membership, Scope, Space, Stats, Storage }
import type { Config } from './core/socle/types-config.ts'
export type { Config }
import type { Comment, InboxAccount, KeywordMatch, KeywordRule, KeywordRuleIn, KeywordSend } from './core/socle/types-inbox.ts'
export type { Comment, InboxAccount, KeywordMatch, KeywordRule, KeywordRuleIn, KeywordSend }
import type { BetaEntry, BetaForm, BetaNet, BetaNetwork, BetaScreen, BetaTiming, LaunchAccess, LaunchMe } from './core/socle/types-launch.ts'
export type { BetaEntry, BetaForm, BetaNet, BetaNetwork, BetaScreen, BetaTiming, LaunchAccess, LaunchMe }
import type { Proposal } from './core/socle/types-library.ts'
export type { Proposal }
import type { CalendarItem, Post, Target } from './core/socle/types-posts.ts'
export type { CalendarItem, Post, Target }
import type { Passkey, TwoFAStatus } from './core/socle/types-security.ts'
export type { Passkey, TwoFAStatus }
import type { Invitation } from './core/socle/types-sharing.ts'
export type { Invitation }
import type { Overview, SeriesPoint, SeriesValues } from './core/socle/types-stats.ts'
import type { GroupAddResult, ScopeArg } from './core/socle/types-accounts.ts'
export type { GroupAddResult, ScopeArg }
import type { Calendar } from './core/socle/types-posts.ts'
export type { Calendar }
export type { Overview, SeriesPoint, SeriesValues }
export type { AccountStats, CalendarDay, DetailedStats, GroupStats, Metric, PlatformStats, StatRow }
/** KPI prédictif d'une publication (GET /calendar?predictions=1 → `forecast`) : types communs du site et de l'app. */
export type { Forecast, ForecastKpi, ForecastMetric } from './core/socle/forecast'

const q = scopeQuery

// Compte
/** Visiteur sans cookie de session : 204 plutôt que 401 (pas d'erreur dans sa console), même issue pour la session. */
export async function getMe(): Promise<Me> {
  const { body } = await callRaw<Me | null>('/api/auth/me?optional=true')
  if (!body) throw new ApiError(401, t('Authentification requise'))
  return body
}

/** Envoi du questionnaire : `final` faux = brouillon d'une étape ; vrai = demande finalisée (e-mail du ticket). */
export type BetaSave = Partial<BetaForm> & { name?: string; step?: number; final?: boolean; timing?: BetaTiming }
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
export const getLaunchStatus = () => call<LaunchStatus>('/api/cm/launch/status')
export const getLaunchMe = () => call<LaunchMe>('/api/cm/launch/me')
export const saveBetaForm = (f: BetaSave) => send<LaunchMe>('PUT', '/api/cm/launch/me', { ...f, lang: getLang() })
/** Le chrono seul. `keepalive` : part même si l'onglet se ferme (envoyé quand la page se cache). */
export const sendTiming = (tm: BetaTiming, keepalive = false) =>
  fetch('/api/cm/launch/me/timing', {
    method: 'POST', keepalive, credentials: 'same-origin', body: JSON.stringify(tm),
    headers: { 'Content-Type': 'application/json', ...appHeaders() },
  }).then(() => undefined, () => undefined)
export const leaveWaitlist = () => send<LaunchMe>('DELETE', '/api/cm/launch/me')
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
/** « Donner mon avis » : texte libre, lu par l'administration. La version du site part avec (version.ts). */
export const sendFeedback = (text: string) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/feedback', { context: 'general', text, client: webClient() })

/** « Donner mon avis » sans compte : formulaire public (anti-robot Turnstile). */
export const getContactConfig = () => send<{ enabled: boolean; turnstile_site_key: string | null }>('GET', '/api/cm/mobile/contact-config')
export const sendContact = (body: { name: string; email: string; message: string; website: string; elapsed_ms: number; turnstile_token: string | null }) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/contact', { ...body, client: webClient() })

/** Version de l'API (GET /api/version, ex. « v1.1.2 ») ; null si elle ne répond pas. */
export const getApiVersion = () => call<{ version: string }>('/api/version').then(r => r.version, () => null)

export const login = (email: string, password: string) => send<Me | TwoFAChallenge>('POST', '/api/auth/login', { email, password })
/** `guard` : anti-robot exigé par l'API pour une inscription faite sur le site, et contexte d'inscription (core/socle/sso.ts). */
export const register = (name: string, email: string, password: string, guard?: SignupGuard) =>
  send<Me>('POST', '/api/auth/register', { name, email, password, account_type: 'perso', invites: [], ...guard })
/** `extras` : contexte d'inscription et jeton Turnstile, lus seulement si le compte est créé (core/socle/sso.ts). */
export const googleLogin = (credential: string, extras?: SsoExtras) =>
  send<Me | TwoFAChallenge>('POST', '/api/auth/google', { credential, ...ssoExtras(extras) })
/** « Continuer avec Apple » : jeton d'Apple, nonce brut, nom donné à la première autorisation, code d'autorisation
 *  (révocation chez Apple à la suppression du compte), contexte d'inscription et jeton Turnstile : core/sso.ts. */
export const appleLogin = (idToken: string, rawNonce: string, name?: string | null, code?: string | null, extras?: SsoExtras) =>
  send<Me | TwoFAChallenge>('POST', APPLE_LOGIN_PATH, appleLoginBody(idToken, rawNonce, name, code, extras))
export const forgotPassword = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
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
export const createGroup = (org: number | null, body: GroupBody) => send<Group>('POST', '/api/cm/groups', { org_id: org, ...body })
export const updateGroup = (org: number | null, id: number, body: GroupBody) => send<Group>('PATCH', `/api/cm/groups/${id}${q(org)}`, body)
export const deleteGroup = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}${q(org)}`)
/** Envoie la photo d'un groupe (corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus) ; le groupe revient avec sa
 *  nouvelle `avatar_url` (GET /api/cm/groups/{id}/avatar, même contrôle d'accès que le groupe). */
export const uploadGroupAvatar = (id: number, file: File) =>
  call<Group>(`/api/cm/groups/${id}/avatar`, { method: 'PUT', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' } })
export const addAccountsToGroup = (org: number | null, target: { group_id: number } | { group_name: string }, accounts: { platform: Platform; account_id: number }[]) =>
  send<GroupAddResult>('POST', `/api/cm/groups/add-accounts${q(org)}`, { ...target, accounts })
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
function connectTracked<T>(platform: Platform, p: Promise<T>): Promise<T> {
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
export const connectFacebookPages = (selection: string, page_ids: string[]) =>
  connectTracked('facebook', send<{ accounts: Account[]; refused: FacebookRefused[]; org_id: number | null }>('POST', '/api/cm/facebook/pages/connect', { selection, page_ids }))
export const disconnect = (org: number | null, a: Account) => {
  const d = platformDef(a.platform).disconnect
  return send<{ ok: boolean; warning: string | null }>('DELETE', `${d.path(a.id)}${d.withOrg ? q(org) : ''}`)
}
export const creatorInfo = (accountId: number) => call<CreatorInfo>(`/api/tiktok/accounts/${accountId}/creator-info`)

// Bibliothèque : dossiers Google Drive partagés avec le robot de Chapote

export const getProposalCount = (s: ScopeArg) => call<{ open: number; by_group?: Record<string, number> }>(`/api/cm/proposals/count${q(s)}`)
// Drive d'archivage des publications de l'outil (connexion Google « drive.file »)
export const startDriveOAuth = (org: number | null, name?: string) =>
  send<{ authorize_url: string }>('POST', '/api/cm/drive/oauth/start', { org_id: org, ...(name ? { name } : {}) })
/** Un stockage Google Drive : `state` et `used_bytes` sont ceux de ce Drive. */
export interface StorageItem extends DriveSettings {
  id: number; name: string; position: number; room_bytes: number | null; error: string | null
  used_bytes: number; state: StorageState
  assign: { accounts?: [Platform, number][]; groups?: number[] } | null
}
export type Storages = Storage & { storages: StorageItem[] }
export const getStorages = (org: number | null) => call<Storages>(`/api/cm/drive/storages${q(org)}`)
/** Durée de conservation des médias publiés de mon tiroir (null : jamais). */
export const putRetention = (retention_days: RetentionDays | null) => send<StorageInfo>('PUT', '/api/cm/storage/retention', { retention_days })
export const addStorage = (org: number | null, from_id: number, name: string) => send<Storages>('POST', `/api/cm/drive/storages${q(org)}`, { from_id, name })
export const patchStorage = (org: number | null, id: number, body: Record<string, unknown>) => send<Storages>('PATCH', `/api/cm/drive/storages/${id}${q(org)}`, body)
export const removeStorage = (org: number | null, id: number) => send<Storages>('DELETE', `/api/cm/drive/storages/${id}${q(org)}`)
export const exchangeDriveOAuth = (code: string, state: string) =>
  send<DriveArchive & { org_id: number | null }>('POST', '/api/cm/drive/oauth/exchange', { code, state })
// Chaînes Twitch de Clip Maker (docs/CM.md, « Twitch »)
export const startTwitchOAuth = () => send<{ authorize_url: string }>('POST', twitchOAuthPath('start'))
export const exchangeTwitchOAuth = (code: string, state: string) => send<TwitchExchange>('POST', twitchOAuthPath('exchange'), { code, state })
export const getTwitchAccounts = () => call<TwitchAccounts>(twitchAccountsPath())
export const disconnectTwitch = (id: number) => send<{ ok: boolean }>('DELETE', twitchAccountsPath(id))

// Transferts de comptes
export const transferAccount = (org: number | null, a: Account, body: { to_email: string }) =>
  send<{ pending: boolean; message: string }>('POST', `/api/cm/accounts/${a.platform}/${a.id}/transfer`, { org_id: org, ...body })
export const getTransfers = () => call<{ incoming: Transfer[]; outgoing: Transfer[] }>('/api/cm/transfers')
export const acceptTransfer = (id: number, org_id: number | null) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/transfers/${id}/accept`, { org_id })
export const declineTransfer = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/transfers/${id}/decline`)
export const cancelTransfer = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/transfers/${id}`)

export type { AgentAction, CommentAgent, RefKind } from './core/socle/references.ts'
/** Compteur de l'onglet Commentaires ; `off` = réglages de notifications coupés (« messages », « instagram:9:comments »…). */
export const getUnread = (off?: string[]) =>
  call<{ comments: number; messages: number; total: number }>(`/api/cm/inbox/unread${off && off.length ? `?off=${encodeURIComponent(off.join(','))}` : ''}`)
/** Le compteur de l'onglet Commentaires (Layout) se relit tout de suite : après « Lu », une réponse… */
export const UNREAD_EVENT = 'cm-unread'
export const refreshUnread = () => { if (typeof window !== 'undefined') window.dispatchEvent(new Event(UNREAD_EVENT)) }

// Références des publications (docs/CM.md « Références ») : une clé du tiroir, une valeur par publication.
export interface RefKey {
  id: number; key: string; label: string; kind: RefKind; description: string | null
  /** Mots-clés dont un message cite {key} (suppression refusée tant qu'il y en a). */
  used_by_rules: number[]
  /** Publications du tiroir sans valeur. */
  missing_count: number; created_at?: string | null
}
export const getReferences = (org: number | null) => call<RefKey[]>(`/api/cm/references${q(org)}`)

// Partage par groupe, invitations reçues, capacités (docs/CM_ROUTINES.md §10 ; page Partage : ./api/sharing.ts)
export interface GroupShare { id: number; email: string; name?: string | null; role: CmRole; role_label?: string; status: 'pending' | 'accepted' | 'declined'; created_at?: string
  /** « Peut modifier les mots-clés » (toujours vrai en Admin) */
  keywords?: boolean }
export const getGroupShares = (id: number) => call<GroupShare[]>(`/api/cm/groups/${id}/shares`)
export const addGroupShare = (id: number, email: string, role: CmRole, keywords?: boolean) =>
  send<GroupShare>('POST', `/api/cm/groups/${id}/shares`, keywords === undefined ? { email, role } : { email, role, keywords })
export const removeGroupShare = (id: number, shareId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}/shares/${shareId}`)
export const requestEmailVerification = () => send<{ ok?: boolean }>('POST', '/api/auth/verify-email/request')
/** Lien du mail de confirmation (page /confirmer-email) : 401 si le jeton est invalide, expiré ou d'une autre adresse. */
export const confirmEmail = (token: string) => send<{ verified: boolean }>('POST', '/api/auth/verify-email/confirm', { token })
export const getInvitations = () => call<Invitation[]>('/api/cm/invitations')
export const acceptInvitation = (id: number) => send<{ org_id?: number | null }>('POST', `/api/cm/invitations/${id}/accept`)
export const declineInvitation = (id: number) => send<{ status: string }>('POST', `/api/cm/invitations/${id}/decline`)
export interface Capabilities { can_publish_any: boolean; accounts: { key: string; platform: Platform; id: number; org_id: number | null; role: CmRole; owner: string | null; mine: boolean }[] }
export const getCapabilities = () => call<Capabilities>('/api/cm/me/capabilities')

export const saveName = (name: string) => send<Me>('PATCH', '/api/auth/me', { name })
export const changePassword = (current_password: string, new_password: string) => send<unknown>('POST', '/api/auth/password', { current_password, new_password })
export const forgotPasswordFor = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
/** « Supprimer mon compte » : mot de passe d'un compte à mot de passe, rien pour Google ou Apple. Erreur : ApiError, à
 *  lire par `deletionErrorOutcome` de core/account-deletion.ts. */
export const deleteAccount = (password?: string) =>
  send<AccountDeleted>('DELETE', '/api/auth/me', password ? { password } : undefined)
export const get2fa = () => call<TwoFAStatus>('/api/auth/2fa/status')

// Cloche, notifications du navigateur et réglages des notifications : ./api/notifications.ts

// Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md). 404 / enabled:false = fonction éteinte.
export interface AiPublic { enabled: boolean; provider?: string | null; policy_version?: string; retention_days?: number; min_age?: number }
export type AiSource = 'inscription' | 'profil' | 'chat' | 'mobile'
export const getAiPublic = () => call<AiPublic>('/api/cm/assistant/public')
export const getAiStatus = () => call<AiStatus>('/api/cm/assistant/status')
export const putAiConsent = (change: Partial<Pick<AiConsent, 'enabled' | AiKind | 'excluded_accounts'>> & { source?: AiSource }) =>
  send<AiStatus>('PUT', '/api/cm/assistant/consent', change)
export const putAiPermissions = (platform: Platform, id: number, perms: Record<AiKind, boolean>) =>
  send<AiStatus>('PUT', `/api/cm/assistant/accounts/${platform}/${id}/permissions`, perms)
export const eraseAiConversations = () => send<{ deleted: number }>('POST', '/api/cm/assistant/conversations/erase')
