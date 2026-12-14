// Appels et types de l'écran Comptes et de la fiche compte (refonte « comptes »).
import { type Account, type Me } from './api'
import { call } from './http'
import { comptesVus } from './analytics'
import { accountsAllPath, erasePath, networksAllPath } from '../core/api-paths.ts'
import { splitNetworks, type TwitchAccountRow } from '../core/networks.ts'
import type { ErasePosts, ErasePreview, EraseResult } from '../core/types-accounts.ts'
export type { ErasePosts, ErasePreview, EraseResult }

/** Compte de la vue « Tous », avec les droits du propriétaire (déconnecter, changer de propriétaire, réglages).
 *  `can_manage` absent (ancien serveur) : on retombe sur « admin et à moi ». */
export type ManagedAccount = Account & { can_manage?: boolean; can_reconnect?: boolean }
export const canManage = (a: ManagedAccount) => a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
/** Reconnecter : le serveur dit si la connexion peut être relancée dans l'espace du compte (son administrateur). */
export const canReconnect = (a: ManagedAccount) => a.can_reconnect ?? (canManage(a) || a.role === 'admin')

/** Tous mes comptes et ceux partagés avec moi, quel que soit le filtre « Afficher » (la page Comptes l'ignore),
 *  y compris les comptes déconnectés gardés (`status: 'disconnected'`, en fin de liste) ; `getAllNetworks` : avec mes
 *  chaînes Twitch. */
// Mesure d'audience : une liste relue termine une connexion de réseau commencée dans l'app (lib/analytics.ts).
export const getAllNetworks = () => call<(ManagedAccount | TwitchAccountRow)[]>(networksAllPath())
  .then(list => { comptesVus(list); return splitNetworks<ManagedAccount>(list) })
export const getAllAccounts = () => call<ManagedAccount[]>(accountsAllPath())
  .then(list => { comptesVus(list); return splitNetworks<ManagedAccount>(list).accounts })

// « Supprimer les données » d'un compte déconnecté (propriétaire seulement ; api/src/services/cm_account_data.py).
const post = <T>(path: string, body?: unknown) => call<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })
export const erasePreview = (a: Pick<Account, 'platform' | 'id' | 'org_id'>, posts: ErasePosts) =>
  call<ErasePreview>(erasePath(a, '', posts))
/** Code à 6 chiffres par e-mail (exigé pour supprimer aussi les fichiers du Drive). */
export const eraseCode = (a: Pick<Account, 'platform' | 'id' | 'org_id'>) =>
  post<{ ticket: string; email: string; expires_in: number }>(erasePath(a, '/code'))
export const eraseAccount = (a: Pick<Account, 'platform' | 'id' | 'org_id'>, body: { posts: ErasePosts; drive: boolean; ticket?: string; code?: string }) =>
  post<EraseResult>(erasePath(a), body)

/** Équipe Chapote (`/api/auth/me` le renvoie ; absent du type Me de l'app). */
export const isSuperadmin = (me: Me | null) => !!(me as (Me & { is_superadmin?: boolean }) | null)?.is_superadmin
