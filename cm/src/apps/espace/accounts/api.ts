// Appels de la page Comptes et de la fiche compte (refonte « comptes ») : demandes de reprise d'un compte
// relié ailleurs (api/src/cm/apps/espace/account_requests/router.py) et droits du propriétaire sur un compte.
import { call, connectTracked, type Account, type FacebookRefused } from '../../../lib/api.ts'
import { scopeQuery as q } from '../../../lib/http'
import { erasePath, networksAllPath, twitchAccountsPath, twitchOAuthPath } from '../../../core/socle/api-paths.ts'
import { platformDef } from '../../../core/socle/platforms.ts'
import type { Platform } from '../../../core/socle/types.ts'
import type { TwitchExchange } from '../../../core/socle/twitch.ts'
import type { GroupAddResult, Transfer } from '../../../core/socle/types-accounts.ts'
import { splitNetworks, type TwitchAccountRow } from '../../../core/socle/networks.ts'
import { testerFailurePath, type TesterFailureBody, type TesterFailureResult, type TesterPlatform } from '../../../core/apps/espace/accounts/meta-testers.ts'
import type { ErasePosts, ErasePreview, EraseResult } from '../../../core/socle/types-accounts.ts'
import type { AccountRequest, RequestStatus } from '../../../core/socle/types-accounts.ts'
import type { ManagedAccount } from '../../../core/socle/types-accounts.ts'
export type { ManagedAccount }
export type { AccountRequest, RequestStatus }
export type { ErasePosts, ErasePreview, EraseResult }

export const canManage = (a: ManagedAccount) => a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
/** Reconnecter : le serveur dit si la connexion peut être relancée dans l'espace du compte (son administrateur). */
export const canReconnect = (a: ManagedAccount) => a.can_reconnect ?? (canManage(a) || a.role === 'admin')
/** Mes réseaux : tous mes comptes et ceux partagés avec moi, y compris les déconnectés gardés (`status: 'disconnected'`),
 *  et les chaînes Twitch que la liste contient. */
export const getAllNetworks = () => call<(ManagedAccount | TwitchAccountRow)[]>(networksAllPath()).then(list => splitNetworks<ManagedAccount>(list))

// « Supprimer les données » d'un compte déconnecté (propriétaire seulement ; api/src/services/cm_account_data.py).
type AccRef = Pick<Account, 'platform' | 'id' | 'org_id'>
export const erasePreview = (a: AccRef, posts: ErasePosts) => call<ErasePreview>(erasePath(a, '', posts))
/** Code à 6 chiffres par e-mail (exigé pour supprimer aussi les fichiers du Drive). */
export const eraseCode = (a: AccRef) =>
  call<{ ticket: string; email: string; expires_in: number }>(erasePath(a, '/code'), { method: 'POST' })
export const eraseAccount = (a: AccRef, body: { posts: ErasePosts; drive: boolean; ticket?: string; code?: string }) =>
  call<EraseResult>(erasePath(a), { method: 'POST', body: JSON.stringify(body) })

export interface AccountRequests { incoming: AccountRequest[]; outgoing: AccountRequest[] }

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export const getAccountRequests = () => call<AccountRequests>('/api/cm/account-requests')
/** Compte déjà relié ailleurs (jeton de reprise reçu à la connexion) : on le DEMANDE à la personne qui le gère. */
export const requestAccount = (claim_token: string, org_id: number | null, message?: string) =>
  send<{ request: AccountRequest; message: string }>('POST', '/api/cm/account-requests', { claim_token, org_id, message: message || undefined })
export const acceptAccountRequest = (id: number) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/account-requests/${id}/accept`)
export const declineAccountRequest = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/account-requests/${id}/decline`)
export const cancelAccountRequest = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/account-requests/${id}`)
export const disputeAccountRequest = (id: number, message: string) =>
  send<{ ok: boolean; message: string }>('POST', `/api/cm/account-requests/${id}/dispute`, { message })

/** Connexion Instagram ou Threads refusée pendant la phase de test : erreur du retour et pseudo envoyés aux admins. */
export const reportTesterFailure = (platform: TesterPlatform, body: TesterFailureBody) =>
  send<TesterFailureResult>('POST', testerFailurePath(platform), body)

export const addAccountsToGroup = (org: number | null, target: { group_id: number } | { group_name: string }, accounts: { platform: Platform; account_id: number }[]) =>
  send<GroupAddResult>('POST', `/api/cm/groups/add-accounts${q(org)}`, { ...target, accounts })
export const connectFacebookPages = (selection: string, page_ids: string[]) =>
  connectTracked('facebook', send<{ accounts: Account[]; refused: FacebookRefused[]; org_id: number | null }>('POST', '/api/cm/facebook/pages/connect', { selection, page_ids }))
export const disconnect = (org: number | null, a: Account) => {
  const d = platformDef(a.platform).disconnect
  return send<{ ok: boolean; warning: string | null }>('DELETE', `${d.path(a.id)}${d.withOrg ? q(org) : ''}`)
}
// Chaînes Twitch de Clip Maker (docs/CM.md, « Twitch »)
export const startTwitchOAuth = () => send<{ authorize_url: string }>('POST', twitchOAuthPath('start'))
export const exchangeTwitchOAuth = (code: string, state: string) => send<TwitchExchange>('POST', twitchOAuthPath('exchange'), { code, state })
export const disconnectTwitch = (id: number) => send<{ ok: boolean }>('DELETE', twitchAccountsPath(id))
// Transferts de comptes
export const transferAccount = (org: number | null, a: Account, body: { to_email: string }) =>
  send<{ pending: boolean; message: string }>('POST', `/api/cm/accounts/${a.platform}/${a.id}/transfer`, { org_id: org, ...body })
export const getTransfers = () => call<{ incoming: Transfer[]; outgoing: Transfer[] }>('/api/cm/transfers')
export const acceptTransfer = (id: number, org_id: number | null) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/transfers/${id}/accept`, { org_id })
export const declineTransfer = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/transfers/${id}/decline`)
export const cancelTransfer = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/transfers/${id}`)
