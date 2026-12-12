// FICHIER COPIÉ depuis shared/cm-core/types-sharing.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { CmRole } from './types-accounts.ts'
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
