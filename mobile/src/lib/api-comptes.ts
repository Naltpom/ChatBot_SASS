// Appels et types de l'écran Comptes et de la fiche compte (refonte « comptes »).
import { getAccounts, type Account, type Me } from './api'

/** Compte de la vue « Tous », avec les droits du propriétaire (déconnecter, changer de propriétaire, réglages).
 *  `can_manage` absent (ancien serveur) : on retombe sur « admin et à moi ». */
export type ManagedAccount = Account & { can_manage?: boolean }
export const canManage = (a: ManagedAccount) => a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
/** Reconnecter : le propriétaire, ou un admin de ce compte. */
export const canReconnect = (a: ManagedAccount) => canManage(a) || a.role === 'admin'

/** Tous mes comptes et ceux partagés avec moi, quel que soit le filtre « Afficher » (la page Comptes l'ignore). */
export const getAllAccounts = () => getAccounts({ org: null, group: null, sel: ['all'] }) as Promise<ManagedAccount[]>

/** Équipe Chapote (`/api/auth/me` le renvoie ; absent du type Me de l'app). */
export const isSuperadmin = (me: Me | null) => !!(me as (Me & { is_superadmin?: boolean }) | null)?.is_superadmin
