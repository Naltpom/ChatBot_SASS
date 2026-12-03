// FICHIER COPIÉ depuis shared/cm-core/api-sharing.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Partage : personnes qui ont accès à ce que je gère, ce qu'on partage avec moi, « Donner accès », partages d'un
// groupe, invitations reçues, liens d'invitation, nom affiché, qui a accès à un compte. Types des réponses et appels,
// communs au site (cm/src/api.ts, api/partage.ts) et à l'app (mobile/src/lib/api.ts, api-partage.ts) : chaque projet
// passe son transport (`sharingCalls({ call, callPage })`, `groupShareCalls`, `invitationCalls`). Contrats : api/src/routers/cm_sharing.py, cm_team.py,
// cm_invite_links.py, services/cm_share.py (share_out).
// Depuis la fusion du 01/12/2026, partager = ajouter quelqu'un à un groupe : plus d'accès à « tous les comptes » ni
// de partage compte par compte. `org_id` désigne le tiroir d'une personne (null = le mien, -N = celui de la personne
// N). Les anciennes routes (/shares, PATCH /people, /people/remove) restent sur le serveur pour les anciennes
// versions de l'app ; ni le site ni l'app ne les appellent plus. La connexion d'un compte dans un groupe
// (startOAuthInGroup) est dans api-accounts.ts.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, type Transport } from './api-base.ts'
import type { Platform } from './platforms.ts'
import type { CmRole, GroupColor } from './types.ts'

const enc = encodeURIComponent

export type ShareStatus = 'accepted' | 'pending' | 'declined'
export interface PersonGroup {
  share_id: number; group_id: number; group_name: string; group_color: GroupColor | null; org_id: number | null
  group_avatar_url?: string | null; group_description?: string | null
  role: CmRole; role_label: string; status: ShareStatus; accounts: number
  /** « Peut modifier les mots-clés » sur ce groupe */
  keywords?: boolean
}
export interface SharePerson {
  email: string; name: string | null; has_account: boolean; status: ShareStatus; role: CmRole; role_label: string
  accounts: number; groups: PersonGroup[]; can_manage: boolean
}

/** Ce qu'une personne partage avec moi : ses groupes dont je suis membre (`org_id` = son tiroir, -N). */
export interface SharedWithMe {
  org_id: number; org_name: string; owner: string | null; role: CmRole; role_label: string; accounts: number
  groups: {
    share_id: number; group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string; accounts: number
    group_avatar_url?: string | null; group_description?: string | null
  }[]
}

/** « Donner accès » : à un groupe existant (`group_id`), ou à un nouveau groupe fait des comptes cochés
 *  (`accounts` + `group_name`, titre proposé = nom du premier compte). */
export interface GiveBody { email: string; role: CmRole; accounts: { platform: Platform; account_id: number }[]; group_id?: number; group_name?: string; keywords?: boolean }
export interface GiveResult {
  org_id: number | null; invited: boolean; group: { id: number; name: string; color: GroupColor | null; avatar_url?: string | null; accounts: { platform: Platform; id: number }[] }
  share: { id: number; group_id: number; email: string; role: CmRole; status: ShareStatus }
}

/** Une personne invitée sur un groupe (share_out du serveur, plus son nom si elle a un compte). Même réponse pour la
 *  liste, l'invitation (ou le changement de niveau : même route) et la relance. */
export interface GroupShare {
  id: number; group_id: number; email: string; name?: string | null; role: CmRole; role_label: string; status: ShareStatus
  /** « Peut modifier les mots-clés » (toujours vrai en Admin) */
  keywords: boolean
  created_at: string | null; responded_at: string | null
}

/** Lien d'invitation à un groupe, à envoyer par message : `url` ouvre l'app (ou la page de repli), `web_url` le site. */
export interface InviteLink { token: string; url: string; web_url: string; role: CmRole; role_label: string; expires_at: string; group_name: string }
/** Aperçu d'un lien d'invitation avant de l'accepter. */
export interface LinkPreview {
  group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string; accounts: number
  group_avatar_url?: string | null; group_description?: string | null
  owner: string | null; invited_by: string | null; expires_at: string; already_member: boolean
}

/** Invitation reçue sur un groupe ; `accounts` : nombre de comptes du groupe. */
export interface Invitation {
  id: number; group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string
  group_avatar_url?: string | null; group_description?: string | null
  owner: string | null; invited_by: string | null; accounts: number; created_at: string
  /** Adresse pas encore confirmée : accepter est refusé (on propose de renvoyer l'e-mail de confirmation). */
  needs_verification?: boolean
}

/** Qui a accès à un compte (fiche du compte) : son propriétaire et les membres de ses groupes. */
export interface AccountAccessPerson {
  user_id: number | null; name: string | null; email: string; role: CmRole; owner?: boolean; you?: boolean; pending?: boolean
  scope: { all: boolean; groups: number[]; accounts: string[] }
}

/** Jeton d'un lien collé (https://cm.chapote.fr/api/cm/join?t=…, chapotecm://join?t=…) ou du jeton seul. */
export function inviteToken(text: string): string | null {
  const s = text.trim()
  const m = /[?&]t=([A-Za-z0-9_-]{16,100})/.exec(s)
  if (m) return m[1]
  return /^[A-Za-z0-9_-]{16,100}$/.test(s) ? s : null
}

// Trois fabriques, découpées selon leur point d'usage : un objet construit garde toutes ses fonctions (Rollup ne sait
// pas en retirer une propriété). Le module principal du site n'instancie que `invitationCalls` et `groupShareCalls`
// (fiche d'un groupe, invitations reçues) ; `sharingCalls` (page Partage) ne l'est que par cm/src/api/partage.ts,
// chargé à la demande.

/** Invitations reçues, et l'e-mail de confirmation qu'exige leur acceptation. Accepter rend le tiroir du groupe
 *  (null : le mien) ; refuser rend le partage (share_out), dont le `status` : pas de champ `ok`. */
export function invitationCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getInvitations: () => t.call<Invitation[]>('/api/cm/invitations'),
    acceptInvitation: (id: number) => send<{ org_id?: number | null }>('POST', `/api/cm/invitations/${id}/accept`),
    declineInvitation: (id: number) => send<{ status: string }>('POST', `/api/cm/invitations/${id}/decline`),
    /** Renvoie l'e-mail de confirmation de l'adresse (accepter une invitation l'exige). */
    requestEmailVerification: () => send<{ ok?: boolean }>('POST', '/api/auth/verify-email/request'),
  }
}

/** Partages d'un groupe (fiche du groupe, admin du groupe). */
export function groupShareCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getGroupShares: (groupId: number) => t.call<GroupShare[]>(`/api/cm/groups/${groupId}/shares`),
    /** Invite, ou change le niveau de quelqu'un déjà invité (même route). `keywords` absent : le serveur garde le sien. */
    addGroupShare: (groupId: number, email: string, role: CmRole, keywords?: boolean) =>
      send<GroupShare>('POST', `/api/cm/groups/${groupId}/shares`, keywords === undefined ? { email, role } : { email, role, keywords }),
    removeGroupShare: (groupId: number, shareId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${groupId}/shares/${shareId}`),
    resendGroupShare: (groupId: number, shareId: number) => send<GroupShare>('POST', `/api/cm/groups/${groupId}/shares/${shareId}/resend`),
  }
}

/** Page Partage : personnes, ce qu'on partage avec moi, « Donner accès », liens d'invitation, nom affiché, accès à un
 *  compte. */
export function sharingCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getSharingPeople: () => t.call<SharePerson[]>('/api/cm/sharing/people'),
    /** Niveau d'une personne sur les groupes donnés (`group_ids`). */
    setPersonRole: (email: string, role: CmRole, group_ids?: number[], keywords?: boolean) =>
      send<SharePerson>('PATCH', `/api/cm/sharing/people/${enc(email)}`, { role, ...(group_ids ? { group_ids } : {}), ...(keywords === undefined ? {} : { keywords }) }),
    resendPerson: (email: string) => send<{ ok: boolean; resent: number }>('POST', `/api/cm/sharing/people/${enc(email)}/resend`),
    removeEverywhere: (email: string) => send<{ ok: boolean }>('DELETE', `/api/cm/sharing/people/${enc(email)}`),
    getSharedWithMe: () => t.call<SharedWithMe[]>('/api/cm/sharing/shared-with-me'),
    /** Quitter un groupe ; sans `group_id` : tous les groupes que cette personne partage avec moi. */
    leaveShare: (org_id: number, group_id?: number) =>
      send<{ ok: boolean }>('POST', '/api/cm/sharing/leave', group_id != null ? { org_id, group_id } : { org_id }),
    giveAccess: (body: GiveBody) => send<GiveResult>('POST', '/api/cm/sharing/give', body),

    // Liens d'invitation (api/src/routers/cm_invite_links.py). Pas d'org_id : le serveur trouve le groupe par son id
    // (l'app l'envoyait, il était ignoré).
    createInviteLink: (groupId: number, role: CmRole) => send<InviteLink>('POST', `/api/cm/groups/${groupId}/invite-link`, { role }),
    revokeInviteLinks: (groupId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${groupId}/invite-link`),
    previewInviteLink: (token: string) => t.call<LinkPreview>(`/api/cm/invite-links/${enc(token)}`),
    acceptInviteLink: (token: string) =>
      send<{ ok: boolean; group_id: number; group_name: string; org_id: number | null; role: CmRole }>('POST', `/api/cm/invite-links/${enc(token)}/accept`),

    /** Nom que voient les personnes avec qui je partage (= nom du compte). */
    getDisplayName: () => t.call<{ display_name: string | null }>('/api/cm/profile').then(p => p.display_name || ''),
    saveDisplayName: (display_name: string) => send<{ display_name: string }>('PATCH', '/api/cm/profile', { display_name }),

    /** Qui a accès à un compte (fiche du compte). */
    accountAccess: (platform: Platform, id: number, org: number | null) =>
      t.call<AccountAccessPerson[]>(`/api/cm/shares/${platform}/${id}${org != null ? `?org_id=${org}` : ''}`),
  }
}
