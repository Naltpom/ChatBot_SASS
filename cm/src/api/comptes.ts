// Appels de la page Comptes et de la fiche compte (refonte « comptes ») : demandes de reprise d'un compte
// relié ailleurs (api/src/routers/cm_account_requests.py) et droits du propriétaire sur un compte.
import { call, type Account, type Platform } from '../api'

/** Compte de la vue « Tous », avec les droits du propriétaire (déconnecter, changer de propriétaire, réglages).
 *  `can_manage` absent (ancien serveur) : on retombe sur « admin et à moi ». */
export type ManagedAccount = Account & { can_manage?: boolean; can_reconnect?: boolean }
export const canManage = (a: ManagedAccount) => a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
/** Reconnecter : le serveur dit si la connexion peut être relancée dans l'espace du compte (son administrateur). */
export const canReconnect = (a: ManagedAccount) => a.can_reconnect ?? (canManage(a) || a.role === 'admin')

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
