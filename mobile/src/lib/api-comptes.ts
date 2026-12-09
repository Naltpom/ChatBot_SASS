// Appels et types de l'écran Comptes et de la fiche compte (refonte « comptes »).
import { type Account, type Me, type Platform } from './api'
import { call } from './http'
import { comptesVus } from './analytics'
import { accountsAllPath, erasePath, networksAllPath } from '../core/api-paths.ts'
import { splitNetworks, type TwitchAccountRow } from '../core/networks.ts'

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
