// FICHIER COPIÉ depuis shared/cm-core/socle/types-sharing.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { CmRole, Group } from './types-accounts.ts'
import type { GroupColor, Platform } from './types.ts'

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
/** Qui a accès à un compte (fiche du compte) : son propriétaire et les membres de ses groupes. */
export interface AccountAccessPerson {
  user_id: number | null; name: string | null; email: string; role: CmRole; owner?: boolean; you?: boolean; pending?: boolean
  scope: { all: boolean; groups: number[]; accounts: string[] }
}

export interface Invitation {
  id: number; group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string
  group_avatar_url?: string | null; group_description?: string | null
  owner: string | null; invited_by: string | null; accounts: number; created_at: string
  /** Adresse pas encore confirmée : accepter est refusé (on propose de renvoyer l'e-mail de confirmation). */
  needs_verification?: boolean
}

/** Groupe avec mes droits dessus (GET /groups) : `can_share` = admin du groupe, `can_rename` = son créateur. */
export type ManagedGroup = Group & { my_role?: CmRole; can_share?: boolean; can_rename?: boolean }

export interface GiveResult {
  org_id: number | null; invited: boolean; group: { id: number; name: string; color: GroupColor | null; avatar_url?: string | null; accounts: { platform: Platform; id: number }[] }
  share: { id: number; group_id: number; email: string; role: CmRole; status: ShareStatus }
}

export interface InviteLink { token: string; url: string; web_url: string; role: CmRole; role_label: string; expires_at: string; group_name: string }

export interface LinkPreview {
  group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string; accounts: number
  group_avatar_url?: string | null; group_description?: string | null
  owner: string | null; invited_by: string | null; expires_at: string; already_member: boolean
}
