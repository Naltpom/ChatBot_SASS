// Appels de la page Partage (api/src/cm/apps/espace/sharing/router.py, cm_team.py, cm_invite_links.py) : personnes qui ont
// accès à ce que je gère, ce qu'on partage avec moi, « Donner accès », liens d'invitation, nom affiché.
// Depuis la fusion du 01/12/2026, partager = ajouter quelqu'un à un groupe : plus d'accès à « tous les comptes »
// ni de partage compte par compte. `org_id` désigne le tiroir d'une personne (null = le mien, -N = celui de la
// personne N). Les anciennes routes (/shares, PATCH /people, /people/remove) restent sur le serveur pour les
// anciennes versions de l'app ; le site ne les appelle plus.
import { call, type CmRole, type Platform } from '../../../lib/api.ts'
import { scopeQuery as q } from '../../../lib/http'
import type { Group, GroupBody } from '../../../core/socle/types-accounts.ts'
import type { GroupColor } from '../../../core/socle/types.ts'
import { oauthPath, platformDef } from '../../../core/socle/platforms.ts'
import { track } from '../../../lib/analytics'
import type { AccountAccessPerson, GiveBody, PersonGroup, SharePerson, ShareStatus, SharedWithMe } from '../../../core/socle/types-sharing.ts'
import type { GiveResult, InviteLink, LinkPreview, ManagedGroup } from '../../../core/socle/types-sharing.ts'
export type { GiveResult, InviteLink, LinkPreview, ManagedGroup }
export type { AccountAccessPerson, GiveBody, PersonGroup, SharePerson, ShareStatus, SharedWithMe }

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })
const enc = encodeURIComponent

export const getSharingPeople = () => call<SharePerson[]>('/api/cm/sharing/people')
/** Niveau d'une personne sur les groupes donnés (`group_ids`). */
export const setPersonRole = (email: string, role: CmRole, group_ids?: number[], keywords?: boolean) =>
  send<SharePerson>('PATCH', `/api/cm/sharing/people/${enc(email)}`, { role, ...(group_ids ? { group_ids } : {}), ...(keywords === undefined ? {} : { keywords }) })
export const resendPerson = (email: string) => send<{ ok: boolean; resent: number }>('POST', `/api/cm/sharing/people/${enc(email)}/resend`)
export const removeEverywhere = (email: string) => send<{ ok: boolean }>('DELETE', `/api/cm/sharing/people/${enc(email)}`)

export const getSharedWithMe = () => call<SharedWithMe[]>('/api/cm/sharing/shared-with-me')
/** Quitter un groupe ; sans `group_id` : tous les groupes que cette personne partage avec moi. */
export const leaveShare = (org_id: number, group_id?: number) =>
  send<{ ok: boolean }>('POST', '/api/cm/sharing/leave', group_id != null ? { org_id, group_id } : { org_id })

export const giveAccess = (body: GiveBody) => send<GiveResult>('POST', '/api/cm/sharing/give', body)

export const resendGroupShare = (groupId: number, shareId: number) => send<unknown>('POST', `/api/cm/groups/${groupId}/shares/${shareId}/resend`)

export const createInviteLink = (groupId: number, role: CmRole) => send<InviteLink>('POST', `/api/cm/groups/${groupId}/invite-link`, { role })
export const revokeInviteLinks = (groupId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${groupId}/invite-link`)
export const previewInviteLink = (token: string) => call<LinkPreview>(`/api/cm/invite-links/${enc(token)}`)
export const acceptInviteLink = (token: string) =>
  send<{ ok: boolean; group_id: number; group_name: string; org_id: number | null; role: CmRole }>('POST', `/api/cm/invite-links/${enc(token)}/accept`)

/** Nom que voient les personnes avec qui je partage (= nom du compte). */
export const getDisplayName = () => call<{ display_name: string | null }>('/api/cm/profile').then(p => p.display_name || '')
export const saveDisplayName = (display_name: string) => send<{ display_name: string }>('PATCH', '/api/cm/profile', { display_name })

/** Connecte un nouveau compte tout droit dans ce groupe. Le compte va dans le tiroir du propriétaire du groupe
 *  (`org` = tiroir du groupe : null pour les miens, -N pour celui d'une autre personne dont je suis admin). */
export const startOAuthInGroup = (platform: Platform, org: number | null, group_id: number) =>
  (track('compte_connexion_debut', { plateforme: platform, groupe: true }), send<{ authorize_url: string }>('POST', oauthPath(platform, 'start'),
    platformDef(platform).oauth === 'meta' ? { org_id: org, group_id } : { org_id: org, app: 'cm', group_id }))

export const accountAccess = (platform: Platform, id: number, org: number | null) =>
  call<AccountAccessPerson[]>(`/api/cm/shares/${platform}/${id}${org != null ? `?org_id=${org}` : ''}`)

export const GROUP_COLORS: GroupColor[] = ['blue', 'sky', 'cyan', 'teal', 'emerald', 'green', 'lime', 'amber', 'orange', 'brown', 'red', 'rose', 'pink', 'purple', 'indigo', 'slate']
export const createGroup = (org: number | null, body: GroupBody) => send<Group>('POST', '/api/cm/groups', { org_id: org, ...body })
export const updateGroup = (org: number | null, id: number, body: GroupBody) => send<Group>('PATCH', `/api/cm/groups/${id}${q(org)}`, body)
export const deleteGroup = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}${q(org)}`)
/** Envoie la photo d'un groupe (corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus) ; le groupe revient avec sa
 *  nouvelle `avatar_url` (GET /api/cm/groups/{id}/avatar, même contrôle d'accès que le groupe). */
export const uploadGroupAvatar = (id: number, file: File) =>
  call<Group>(`/api/cm/groups/${id}/avatar`, { method: 'PUT', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' } })
// Partage par groupe et invitations reçues (docs/CM_ROUTINES.md §10)
export interface GroupShare { id: number; email: string; name?: string | null; role: CmRole; role_label?: string; status: 'pending' | 'accepted' | 'declined'; created_at?: string
  /** « Peut modifier les mots-clés » (toujours vrai en Admin) */
  keywords?: boolean }
export const getGroupShares = (id: number) => call<GroupShare[]>(`/api/cm/groups/${id}/shares`)
export const addGroupShare = (id: number, email: string, role: CmRole, keywords?: boolean) =>
  send<GroupShare>('POST', `/api/cm/groups/${id}/shares`, keywords === undefined ? { email, role } : { email, role, keywords })
export const removeGroupShare = (id: number, shareId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}/shares/${shareId}`)
export const acceptInvitation = (id: number) => send<{ org_id?: number | null }>('POST', `/api/cm/invitations/${id}/accept`)
export const declineInvitation = (id: number) => send<{ status: string }>('POST', `/api/cm/invitations/${id}/decline`)
