// Appels de la page Comptes et de la fiche compte (refonte « comptes ») : demandes de reprise d'un compte
// relié ailleurs (api/src/routers/cm_account_requests.py) et droits du propriétaire sur un compte.
import { call, type Account, type Platform } from '../api'
import { erasePath, networksAllPath } from '../core/api-paths.ts'
import { splitNetworks, type TwitchAccountRow } from '../core/networks.ts'
import { testerFailurePath, type TesterFailureBody, type TesterFailureResult, type TesterPlatform } from '../core/meta-testers.ts'

/** Compte de la vue « Tous », avec les droits du propriétaire (déconnecter, changer de propriétaire, réglages).
 *  `can_manage` absent (ancien serveur) : on retombe sur « admin et à moi ». */
export type ManagedAccount = Account & { can_manage?: boolean; can_reconnect?: boolean }
export const canManage = (a: ManagedAccount) => a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
/** Reconnecter : le serveur dit si la connexion peut être relancée dans l'espace du compte (son administrateur). */
export const canReconnect = (a: ManagedAccount) => a.can_reconnect ?? (canManage(a) || a.role === 'admin')
/** Mes réseaux : tous mes comptes et ceux partagés avec moi, y compris les déconnectés gardés (`status: 'disconnected'`),
 *  et les chaînes Twitch que la liste contient. */
export const getAllNetworks = () => call<(ManagedAccount | TwitchAccountRow)[]>(networksAllPath()).then(list => splitNetworks<ManagedAccount>(list))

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
export const erasePreview = (a: AccRef, posts: ErasePosts) => call<ErasePreview>(erasePath(a, '', posts))
/** Code à 6 chiffres par e-mail (exigé pour supprimer aussi les fichiers du Drive). */
export const eraseCode = (a: AccRef) =>
  call<{ ticket: string; email: string; expires_in: number }>(erasePath(a, '/code'), { method: 'POST' })
export const eraseAccount = (a: AccRef, body: { posts: ErasePosts; drive: boolean; ticket?: string; code?: string }) =>
  call<EraseResult>(erasePath(a), { method: 'POST', body: JSON.stringify(body) })

export type RequestStatus = 'pending' | 'accepted' | 'declined' | 'cancelled' | 'expired'
export interface AccountRequest {
  id: number; platform: Platform; account_id: number; account_name: string | null; message: string | null
  status: RequestStatus; disputed: boolean; can_dispute: boolean; expires_at: string; created_at: string
  /** Demandes reçues seulement : qui demande le compte. */
  requester?: { name: string | null; email: string | null }
}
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
