// Appels de la page Comptes et de la fiche compte (refonte « comptes ») : demandes de reprise d'un compte
// relié ailleurs (api/src/routers/cm_account_requests.py), suppression des données d'un compte déconnecté et droits
// du propriétaire sur un compte. Types, règles et chemins communs avec l'app : core/api-accounts.ts.
import { call, callPage } from '../api'
import { accountAdminCalls } from '../core/api-accounts.ts'

export { canManage, canReconnect } from '../core/api-accounts.ts'
export type {
  AccountRequest, AccountRequests, ErasePosts, ErasePreview, EraseResult, ManagedAccount, RequestStatus,
} from '../core/api-accounts.ts'

export const {
  getAllAccounts, erasePreview, eraseCode, eraseAccount,
  getAccountRequests, requestAccount, acceptAccountRequest, declineAccountRequest, cancelAccountRequest, disputeAccountRequest,
} = accountAdminCalls({ call, callPage })
