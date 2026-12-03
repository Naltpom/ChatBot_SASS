// FICHIER COPIÉ depuis shared/cm-core/api-groups.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Groupes de comptes : type, liste, création, modification, suppression, ajout en lot. Types et appels communs au
// site (cm/src/api.ts, api/partage.ts) et à l'app (mobile/src/lib/api.ts, api-partage.ts) : chaque projet passe son
// transport (`groupsCalls({ call, callPage })`). Les règles d'affichage sont dans groups.ts ; l'envoi de la photo
// (uploadGroupAvatar : un File sur le site, expo-file-system dans l'app) reste dans chaque projet (groupAvatarPath).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { ALL, jsonInit, scopeQuery as q, type ScopeArg, type Transport } from './api-base.ts'
import type { Platform } from './platforms.ts'
import type { CmRole, GroupColor } from './types.ts'

/** Groupe de comptes : appartient à une personne (`org_id` : null = à moi, -N = à la personne N), photo
 *  (`avatar_url`, par défaut celle du premier compte), titre et description. Règles communes : groups.ts. */
export interface Group {
  id: number; org_id?: number | null; name: string; color: GroupColor | null; accounts: { platform: Platform; id: number }[]
  avatar_url?: string | null; description?: string | null
  /** À moi ; sinon le nom de sa propriétaire. */
  mine?: boolean; owner_name?: string | null
}
/** Groupe avec mes droits dessus (GET /groups) : `can_share` = admin du groupe, `can_rename` = son créateur. Le
 *  serveur donne toujours son tiroir (`org_id`). */
export type ManagedGroup = Group & { org_id: number | null; my_role?: CmRole; can_share?: boolean; can_rename?: boolean }

/** Création ou modification d'un groupe. */
export type GroupBody = {
  name?: string; color?: GroupColor; description?: string; accounts?: { platform: Platform; account_id: number }[]
  /** Adresse https d'une image, ou null pour revenir à la photo du premier compte. */
  avatar_url?: string | null
}

/** « Ajouter à un groupe » en lot (page Comptes) : groupe existant ou nouveau (par son nom), un résultat par compte. */
export type GroupAddStatus = 'added' | 'already' | 'not_yours' | 'not_found' | 'full'
export interface GroupAddResult {
  group: Group & { org_id?: number | null; can_share?: boolean; can_rename?: boolean }; created: boolean
  results: { platform: Platform; account_id: number; status: GroupAddStatus }[]; counts: Record<GroupAddStatus, number>
}

/** Appels des groupes, sur le transport du projet. */
export function groupsCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  const getGroups = (s: ScopeArg) => t.call<Group[]>(`/api/cm/groups${q(s)}`)
  return {
    getGroups,
    /** Tous mes groupes et ceux partagés avec moi, chacun avec son tiroir (/api/cm/groups?scope=all). */
    getAllGroups: () => getGroups(ALL) as Promise<(Group & { org_id: number | null })[]>,
    createGroup: (org: number | null, body: GroupBody) => send<Group>('POST', '/api/cm/groups', { org_id: org, ...body }),
    updateGroup: (org: number | null, id: number, body: GroupBody) => send<Group>('PATCH', `/api/cm/groups/${id}${q(org)}`, body),
    deleteGroup: (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}${q(org)}`),
    addAccountsToGroup: (org: number | null, target: { group_id: number } | { group_name: string }, accounts: { platform: Platform; account_id: number }[]) =>
      send<GroupAddResult>('POST', `/api/cm/groups/add-accounts${q(org)}`, { ...target, accounts }),
  }
}
