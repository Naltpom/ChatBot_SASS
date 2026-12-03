// FICHIER COPIÉ depuis shared/cm-core/api-accounts.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Comptes : liste, connexion (OAuth), déconnexion, transferts, demandes de reprise, suppression des données d'un
// compte déconnecté, capacités. Types des réponses et appels, communs au site (cm/src/api.ts, api/comptes.ts,
// api/partage.ts) et à l'app (mobile/src/lib/api.ts, api-comptes.ts, api-partage.ts) : chaque projet passe son
// transport (`accountsCalls({ call, callPage })`). Restent dans chaque projet : l'ouverture de l'autorisation dans le
// navigateur du téléphone (openAuthorize, app) et le choix des Pages Facebook (exchangeFacebook, connectFacebookPages,
// site seul).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, scopeQuery as q, type ListOpts, type ScopeArg, type Transport } from './api-base.ts'
import { accountsAllPath, erasePath } from './api-paths.ts'
import { oauthPath, platformDef, type Platform } from './platforms.ts'
import type { AccountStatus, CmRole } from './types.ts'
import type { Stats } from './api-stats.ts'

export interface Account {
  platform: Platform; id: number; name: string | null; avatar_url: string | null
  needs_reconnect: boolean; can_publish: boolean; stats_available: boolean; connected_at: string | null
  mode: 'api' | 'routine'; can_direct?: boolean; can_draft?: boolean; handle?: string | null; username?: string; public_domain_only?: boolean
  /** Instagram, Threads, Facebook : permissions que l'app demande maintenant et que ce compte n'a pas encore données (reconnecter). */
  missing_scopes?: string[]
  /** Page Facebook : identifiant et catégorie de la Page (son nom est `name`, `username` peut manquer). */
  page_id?: string | null; category?: string | null
  /** État (serveur à jour) : connecté, droits à mettre à jour, expiré, ou déconnecté (gardé jusqu'à « Supprimer les données »). */
  status?: AccountStatus; disconnected_at?: string | null
  stats: Stats | null
  /** Vue « Tous » (?scope=) : tiroir du compte (null = le mien, -N = celui de la personne N), son propriétaire, mien ?,
   *  ses groupes, mes droits dessus. */
  org_id?: number | null; owner?: string | null; mine?: boolean; groups?: number[]; role?: CmRole
}

/** Compte de la vue « Tous », avec les droits du propriétaire (déconnecter, changer de propriétaire, réglages).
 *  `can_manage` absent (ancien serveur) : on retombe sur « admin et à moi ». */
export type ManagedAccount = Account & { can_manage?: boolean; can_reconnect?: boolean }
export const canManage = (a: ManagedAccount) => a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
/** Reconnecter : le serveur dit si la connexion peut être relancée dans l'espace du compte (son administrateur). */
export const canReconnect = (a: ManagedAccount) => a.can_reconnect ?? (canManage(a) || a.role === 'admin')

/** Options du créateur TikTok (avant une publication directe). */
export interface Creator {
  nickname: string | null; username: string | null; avatar_url: string | null; privacy_level_options: string[]
  comment_disabled: boolean; duet_disabled: boolean; stitch_disabled: boolean; max_video_post_duration_sec: number | null
}
export interface CreatorInfo { can_post: boolean; reason_code?: string; message?: string; creator: Creator | null }

/** Transfert d'un compte à une autre personne (par e-mail). */
export interface Transfer { id: number; platform: Platform; account_id: number; account_name: string | null; to_email: string; from: string | null; status: string; expires_at: string; created_at: string }

/** Demande de reprise d'un compte relié ailleurs : l'espace actuel accepte ou refuse ; sinon réclamation au support. */
export type RequestStatus = 'pending' | 'accepted' | 'declined' | 'cancelled' | 'expired'
export interface AccountRequest {
  id: number; platform: Platform; account_id: number; account_name: string | null; message: string | null
  status: RequestStatus; disputed: boolean; can_dispute: boolean; expires_at: string; created_at: string
  /** Demandes reçues seulement : qui demande le compte. */
  requester?: { name: string | null; email: string | null }
}
export interface AccountRequests { incoming: AccountRequest[]; outgoing: AccountRequest[] }

// « Supprimer les données » d'un compte déconnecté (propriétaire seulement ; api/src/services/cm_account_data.py).
export type ErasePosts = 'future' | 'all'
export interface ErasePreview {
  account: { platform: Platform; id: number; name: string | null }
  posts: ErasePosts
  counts: { future: number; all: number; targets: number; posts_deleted: number; posts_kept_for_others: number; stats_days: number }
  posts_list: { id: number; title: string }[]
  groups: { id: number; name: string; deleted: boolean }[]
  drive: { post_id: number; title: string; folder_url: string | null; files: { kind: string; label: string }[] }[]
  drive_files: number
}
export interface EraseResult {
  ok: boolean; account: string | null; targets_deleted: number; posts_deleted: number; posts_kept_for_others: number
  groups_left: number; groups_deleted: string[]; drive_files_trashed: number
}
type AccRef = Pick<Account, 'platform' | 'id' | 'org_id'>

/** Mes droits sur un compte (GET /me/capabilities). Pas « Capability » : ce nom est celui des capacités d'une
 *  plateforme (platforms.ts). */
export interface AccountCapability { key: string; platform: Platform; id: number; org_id: number | null; role: CmRole; owner: string | null; mine: boolean }
export interface Capabilities { can_publish_any: boolean; accounts: AccountCapability[] }

/** Corps de POST /<plateforme>/oauth/start : les plateformes de Meta (Instagram, Threads, Facebook) ne prennent que le
 *  tiroir (et le groupe) ; les autres disent aussi quelle application revient (`app: 'cm'`) et, sur le site,
 *  l'essai des commentaires. `groupId` : le compte connecté va tout droit dans ce groupe. */
export function oauthStartBody(platform: Platform, org: number | null, opts: { groupId?: number | null; commentsTest?: boolean } = {}): Record<string, unknown> {
  const group = opts.groupId != null ? { group_id: opts.groupId } : {}
  if (platformDef(platform).oauth === 'meta') return { org_id: org, ...group }
  return { org_id: org, app: 'cm', ...(opts.commentsTest ? { comments_test: true } : {}), ...group }
}

// Deux fabriques, découpées selon leur point d'usage : un objet construit garde toutes ses fonctions (Rollup ne sait
// pas en retirer une propriété). Le module principal du site n'instancie que `accountsCalls` ; `accountAdminCalls`
// (page Comptes et fiche compte : vue « Tous », demandes de reprise, suppression des données) ne l'est que par
// cm/src/api/comptes.ts, chargé à la demande.

/** Appels des comptes (connexion, synchronisation, déconnexion, transferts, droits), sur le transport du projet. */
export function accountsCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getAccounts: (s: ScopeArg, opts: ListOpts = {}) => t.call<Account[]>(`/api/cm/accounts${q(s, { ...opts })}`),
    syncAccount: (org: number | null, a: Account) => send<Account>('POST', `/api/cm/accounts/${a.platform}/${a.id}/sync${q(org)}`),
    setYoutubeAccount: (org: number | null, id: number, body: { public_domain_only: boolean }) =>
      send<Account>('PATCH', `/api/cm/accounts/youtube/${id}${q(org)}`, body),
    startOAuth: (platform: Platform, org: number | null, opts: { commentsTest?: boolean } = {}) =>
      send<{ authorize_url: string }>('POST', oauthPath(platform, 'start'), oauthStartBody(platform, org, opts)),
    /** Connecte un nouveau compte tout droit dans ce groupe ; il va dans le tiroir du propriétaire du groupe (`org`). */
    startOAuthInGroup: (platform: Platform, org: number | null, group_id: number) =>
      send<{ authorize_url: string }>('POST', oauthPath(platform, 'start'), oauthStartBody(platform, org, { groupId: group_id })),
    /** Pas pour une plateforme à choix de Pages (Facebook) : son échange rend les Pages à choisir (site). */
    exchangeOAuth: (platform: Platform, code: string, state: string) =>
      send<{ account: unknown; org_id: number | null }>('POST', oauthPath(platform, 'exchange'), { code, state }),
    addRoutineAccount: (org: number | null, username: string) =>
      send<Account>('POST', '/api/cm/instagram/routine-accounts', { org_id: org, username }),
    disconnect: (org: number | null, a: Account) => {
      const d = platformDef(a.platform).disconnect
      return send<{ ok: boolean; warning: string | null }>('DELETE', `${d.path(a.id)}${d.withOrg ? q(org) : ''}`)
    },
    creatorInfo: (accountId: number) => t.call<CreatorInfo>(`/api/tiktok/accounts/${accountId}/creator-info`),

    // Transferts
    transferAccount: (org: number | null, a: Account, body: { to_email: string }) =>
      send<{ pending: boolean; message: string }>('POST', `/api/cm/accounts/${a.platform}/${a.id}/transfer`, { org_id: org, ...body }),
    getTransfers: () => t.call<{ incoming: Transfer[]; outgoing: Transfer[] }>('/api/cm/transfers'),
    acceptTransfer: (id: number, org_id: number | null) =>
      send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/transfers/${id}/accept`, { org_id }),
    declineTransfer: (id: number) => send<{ ok: boolean }>('POST', `/api/cm/transfers/${id}/decline`),
    cancelTransfer: (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/transfers/${id}`),

    getCapabilities: () => t.call<Capabilities>('/api/cm/me/capabilities'),
  }
}

/** Page Comptes et fiche compte : vue « Tous », demandes de reprise, suppression des données d'un compte déconnecté. */
export function accountAdminCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    /** Tous mes comptes et ceux partagés avec moi, quel que soit le filtre affiché (page Comptes), y compris les
     *  comptes déconnectés gardés (`status: 'disconnected'`). */
    getAllAccounts: () => t.call<ManagedAccount[]>(accountsAllPath()),

    // Demandes de reprise
    getAccountRequests: () => t.call<AccountRequests>('/api/cm/account-requests'),
    /** Compte déjà relié ailleurs (jeton de reprise reçu à la connexion) : on le DEMANDE à la personne qui le gère. */
    requestAccount: (claim_token: string, org_id: number | null, message?: string) =>
      send<{ request: AccountRequest; message: string }>('POST', '/api/cm/account-requests', { claim_token, org_id, message: message || undefined }),
    acceptAccountRequest: (id: number) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/account-requests/${id}/accept`),
    declineAccountRequest: (id: number) => send<{ ok: boolean }>('POST', `/api/cm/account-requests/${id}/decline`),
    cancelAccountRequest: (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/account-requests/${id}`),
    disputeAccountRequest: (id: number, message: string) =>
      send<{ ok: boolean; message: string }>('POST', `/api/cm/account-requests/${id}/dispute`, { message }),

    // Suppression des données d'un compte déconnecté
    erasePreview: (a: AccRef, posts: ErasePosts) => t.call<ErasePreview>(erasePath(a, '', posts)),
    /** Code à 6 chiffres par e-mail (exigé pour supprimer aussi les fichiers du Drive). */
    eraseCode: (a: AccRef) => send<{ ticket: string; email: string; expires_in: number }>('POST', erasePath(a, '/code')),
    eraseAccount: (a: AccRef, body: { posts: ErasePosts; drive: boolean; ticket?: string; code?: string }) =>
      send<EraseResult>('POST', erasePath(a), body),
  }
}
