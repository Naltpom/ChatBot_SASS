// Appels de la page Partage (api/src/routers/cm_sharing.py, cm_team.py, cm_invite_links.py) : personnes qui ont
// accès à ce que je gère, ce qu'on partage avec moi, « Donner accès », liens d'invitation, nom affiché.
// Les anciennes routes (/shares, PATCH /people, /people/remove) restent sur le serveur pour les anciennes versions
// de l'app ; le site ne les appelle plus.
import { call, type CmRole, type Group, type GroupColor, type Platform } from '../api'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })
const enc = encodeURIComponent

/** Groupe avec mes droits dessus (GET /groups) : `can_share` = admin du groupe, `can_rename` = son créateur. */
export type ManagedGroup = Group & { my_role?: CmRole; can_share?: boolean; can_rename?: boolean }

export type ShareStatus = 'accepted' | 'pending' | 'declined'
export interface PersonGroup {
  share_id: number; group_id: number; group_name: string; group_color: GroupColor | null; org_id: number
  role: CmRole; role_label: string; status: ShareStatus; accounts: number
  /** « Peut modifier les mots-clés » sur ce groupe */
  keywords?: boolean
}
export interface OtherAccess { org_id: number; role: CmRole; role_label: string; all: boolean; accounts: number; pending: boolean; owner: boolean; team_admin: boolean }
export interface SharePerson {
  email: string; name: string | null; has_account: boolean; status: ShareStatus; role: CmRole; role_label: string
  accounts: number; groups: PersonGroup[]; other_access: OtherAccess[]; can_manage: boolean
}
export const getSharingPeople = () => call<SharePerson[]>('/api/cm/sharing/people')
/** Sans `group_ids` : tous ses groupes que je gère, et ses accès d'avant. */
export const setPersonRole = (email: string, role: CmRole, group_ids?: number[], keywords?: boolean) =>
  send<SharePerson>('PATCH', `/api/cm/sharing/people/${enc(email)}`, { role, ...(group_ids ? { group_ids } : {}), ...(keywords === undefined ? {} : { keywords }) })
export const resendPerson = (email: string) => send<{ ok: boolean; resent: number }>('POST', `/api/cm/sharing/people/${enc(email)}/resend`)
export const removeEverywhere = (email: string) => send<{ ok: boolean }>('DELETE', `/api/cm/sharing/people/${enc(email)}`)

export interface SharedWithMe {
  org_id: number; org_name: string; owner: string | null; role: CmRole; role_label: string; accounts: number
  groups: { share_id: number; group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string; accounts: number }[]
  full_access: { role: CmRole; role_label: string } | null
}
export const getSharedWithMe = () => call<SharedWithMe[]>('/api/cm/sharing/shared-with-me')
/** Sans `group_id` : tout ce que cette personne partage avec moi. */
export const leaveShare = (org_id: number, group_id?: number) =>
  send<{ ok: boolean }>('POST', '/api/cm/sharing/leave', group_id != null ? { org_id, group_id } : { org_id })

export interface GiveBody { email: string; role: CmRole; accounts: { platform: Platform; account_id: number }[]; group_id?: number; group_name?: string; keywords?: boolean }
export interface GiveResult {
  org_id: number; invited: boolean; group: { id: number; name: string; color: GroupColor | null; accounts: { platform: Platform; id: number }[] }
  share: { id: number; group_id: number; email: string; role: CmRole; status: ShareStatus }
}
export const giveAccess = (body: GiveBody) => send<GiveResult>('POST', '/api/cm/sharing/give', body)

export const resendGroupShare = (groupId: number, shareId: number) => send<unknown>('POST', `/api/cm/groups/${groupId}/shares/${shareId}/resend`)

export interface InviteLink { token: string; url: string; web_url: string; role: CmRole; role_label: string; expires_at: string; group_name: string }
export const createInviteLink = (groupId: number, role: CmRole) => send<InviteLink>('POST', `/api/cm/groups/${groupId}/invite-link`, { role })
export const revokeInviteLinks = (groupId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${groupId}/invite-link`)
export interface LinkPreview {
  group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string; accounts: number
  owner: string | null; invited_by: string | null; expires_at: string; already_member: boolean
}
export const previewInviteLink = (token: string) => call<LinkPreview>(`/api/cm/invite-links/${enc(token)}`)
export const acceptInviteLink = (token: string) =>
  send<{ ok: boolean; group_id: number; group_name: string; org_id: number | null; role: CmRole }>('POST', `/api/cm/invite-links/${enc(token)}/accept`)

/** Nom que voient les personnes avec qui je partage (= nom du compte). */
export const getDisplayName = () => call<{ display_name: string | null }>('/api/cm/profile').then(p => p.display_name || '')
export const saveDisplayName = (display_name: string) => send<{ display_name: string }>('PATCH', '/api/cm/profile', { display_name })

/** Admin d'un groupe partagé : connecte un de ses comptes tout droit dans ce groupe. */
export const startOAuthInGroup = (platform: Platform, org: number | null, group_id: number) =>
  platform === 'instagram' || platform === 'threads' || platform === 'facebook'
    ? send<{ authorize_url: string }>('POST', `/api/cm/${platform}/oauth/start`, { org_id: org, group_id })
    : send<{ authorize_url: string }>('POST', `/api/${platform}/oauth/start`, { org_id: org, app: 'cm', group_id })

/** Qui a accès à un compte (fiche du compte) : toute l'équipe, ou par partage du compte ou d'un de ses groupes. */
export interface AccountAccessPerson {
  user_id: number | null; name: string | null; email: string; role: CmRole; owner?: boolean; you?: boolean; pending?: boolean
  scope: { all: boolean; groups: number[]; accounts: string[] }
}
export const accountAccess = (platform: Platform, id: number, org: number | null) =>
  call<AccountAccessPerson[]>(`/api/cm/shares/${platform}/${id}${org != null ? `?org_id=${org}` : ''}`)
