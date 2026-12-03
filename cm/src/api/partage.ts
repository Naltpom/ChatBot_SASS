// Appels de la page Partage (api/src/routers/cm_sharing.py, cm_team.py, cm_invite_links.py) : personnes qui ont
// accès à ce que je gère, ce qu'on partage avec moi, « Donner accès », liens d'invitation, nom affiché. Types et
// appels communs avec l'app (core/api-sharing.ts) ; les partages d'un groupe et les invitations reçues sont aussi
// exportés par ../api.
import { call, callPage } from '../api'
import { accountsCalls } from '../core/api-accounts.ts'
import { groupShareCalls, sharingCalls } from '../core/api-sharing.ts'

/** Groupe avec mes droits dessus (GET /groups) : type commun (core/api-groups.ts). */
export type { ManagedGroup } from '../core/api-groups.ts'
export type {
  AccountAccessPerson, GiveBody, GiveResult, GroupShare, InviteLink, LinkPreview, PersonGroup, SharedWithMe, SharePerson, ShareStatus,
} from '../core/api-sharing.ts'

export const {
  getSharingPeople, setPersonRole, resendPerson, removeEverywhere, getSharedWithMe, leaveShare, giveAccess,
  createInviteLink, revokeInviteLinks, previewInviteLink, acceptInviteLink, getDisplayName, saveDisplayName, accountAccess,
} = sharingCalls({ call, callPage })
export const { resendGroupShare } = groupShareCalls({ call, callPage })

/** Connecte un nouveau compte tout droit dans ce groupe. Le compte va dans le tiroir du propriétaire du groupe
 *  (`org` = tiroir du groupe : null pour les miens, -N pour celui d'une autre personne dont je suis admin). Corps
 *  commun avec startOAuth et l'app (core/api-accounts.ts → oauthStartBody). */
export const { startOAuthInGroup } = accountsCalls({ call, callPage })
