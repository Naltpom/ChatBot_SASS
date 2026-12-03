// Appels et types de l'écran Comptes et de la fiche compte (refonte « comptes ») : communs avec le site
// (core/api-accounts.ts), branchés sur le transport de l'app.
import { type Me } from './api'
import { call, callPage } from './http'
import { accountAdminCalls } from '../core/api-accounts.ts'

/** Compte de la vue « Tous » avec les droits du propriétaire, droits (gérer, reconnecter), « Supprimer les données ». */
export { canManage, canReconnect } from '../core/api-accounts.ts'
export type { ErasePosts, ErasePreview, ManagedAccount } from '../core/api-accounts.ts'
export const { getAllAccounts, erasePreview, eraseCode, eraseAccount } = accountAdminCalls({ call, callPage })

/** Équipe Chapote (`/api/auth/me` → is_superadmin, type commun Me : core/api-auth.ts). */
export const isSuperadmin = (me: Me | null) => !!me?.is_superadmin
