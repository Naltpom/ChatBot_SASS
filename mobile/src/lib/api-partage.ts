// Appels de l'écran Partage (mêmes routes que le site, cm/src/api/partage.ts) : personnes qui ont accès à ce que je
// gère, ce qu'on partage avec moi, « Donner accès », partages d'un groupe, liens d'invitation, nom affiché. Types et
// appels communs avec le site (core/api-sharing.ts) ; invitations reçues et création d'un lien : ./api.ts.
// L'app n'appelle plus PATCH /people ni /people/remove (anciennes versions seulement).
import { call, callPage } from './http'
import { accountsCalls } from '../core/api-accounts.ts'
import { groupShareCalls, sharingCalls } from '../core/api-sharing.ts'

/** Groupe avec mes droits dessus (`can_share` = admin du groupe, `can_rename` = sa propriétaire) : commun avec le site. */
export type { ManagedGroup } from '../core/api-groups.ts'
export type {
  AccountAccessPerson, GiveBody, GiveResult, GroupShare, LinkPreview, PersonGroup, SharedWithMe, SharePerson, ShareStatus,
} from '../core/api-sharing.ts'

export const {
  getSharingPeople, setPersonRole, resendPerson, removeEverywhere, getSharedWithMe, leaveShare, giveAccess,
  previewInviteLink, acceptInviteLink, getDisplayName, saveDisplayName, accountAccess,
} = sharingCalls({ call, callPage })
export const { getGroupShares, addGroupShare, removeGroupShare, resendGroupShare } = groupShareCalls({ call, callPage })

/** Connexion d'un nouveau compte directement dans un groupe que j'administre (fiche du groupe), comme le site : le
 *  serveur le range dans le groupe au retour de la plateforme, dans le tiroir de la propriétaire du groupe (`org`). */
export const { startOAuthInGroup } = accountsCalls({ call, callPage })
