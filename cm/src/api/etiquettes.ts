// Étiquettes des commentaires, lot 1 (docs/CM_FLAGS.md §3 ; api/src/routers/cm_flags.py) : catalogue du tiroir
// (système, tous mes comptes, comptes et groupes), propositions des routines à valider, réglage « Classer à partir
// du », étiquettes d'un commentaire (poser, retirer, confirmer, en lot) et résumé. `org` désigne le tiroir (null = le
// mien, -N = celui de la personne N) ; pour un commentaire, le serveur retrouve le tiroir à partir du commentaire.
// Règles pures (mode le plus strict, repli, puces, touches 1-9) : ../core/flags.ts.
import { call, scopeQuery, type Comment, type ScopeArg } from '../api'
import type { CommentFlag, Flag, FlagKind, FlagStatus, ReplyMode } from '../core/flags.ts'
export type { CommentFlag, Flag, FlagKind, FlagStatus, ReplyMode } from '../core/flags.ts'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })
const enc = encodeURIComponent

// ---- Catalogue
/** Sans `account` : tout le catalogue du tiroir ; avec : les étiquettes qui s'appliquent à ce compte (« instagram:1 »).
 *  Défaut `status=active` (les proposées viennent en plus pour un administrateur). */
export const getFlags = (org: number | null, opts: { account?: string | null; status?: FlagStatus | 'all' } = {}) =>
  call<Flag[]>(`/api/cm/flags${scopeQuery(org, { account: opts.account || undefined, status: opts.status })}`)
export interface FlagIn {
  key?: string; label: string; color?: string; kind?: FlagKind; description?: string | null; value_label?: string | null
  reply_mode?: ReplyMode; accounts?: string[]; groups?: number[]
}
export type FlagPatch = Partial<Omit<FlagIn, 'key'>> & { position?: number; status?: 'active' | 'archived' }
/** Administrateur du tiroir : l'étiquette est active tout de suite. `existing` : une étiquette du même nom existait. */
export const createFlag = (org: number | null, body: FlagIn) => send<Flag & { existing?: boolean }>('POST', `/api/cm/flags${scopeQuery(org)}`, body)
export const updateFlag = (org: number | null, id: number, body: FlagPatch) => send<Flag>('PATCH', `/api/cm/flags/${id}${scopeQuery(org)}`, body)
export const approveFlag = (org: number | null, id: number) => send<Flag>('POST', `/api/cm/flags/${id}/approve${scopeQuery(org)}`)
/** Refusée : ses poses sont supprimées et une routine ne peut plus la reproposer. */
export const rejectFlag = (org: number | null, id: number) => send<Flag>('POST', `/api/cm/flags/${id}/reject${scopeQuery(org)}`)

// ---- « Classer à partir du » (null = tout l'historique)
export interface FlagSettings { default: { classify_since: string | null }; accounts: { account: string; classify_since: string | null }[] }
export const getFlagSettings = (org: number | null) => call<FlagSettings>(`/api/cm/flags/settings${scopeQuery(org)}`)
/** Sans `account` : le réglage par défaut du tiroir. Relire ensuite avec getFlagSettings. */
export const putFlagSettings = (org: number | null, body: { account?: string; classify_since: string | null }) =>
  send<unknown>('PUT', `/api/cm/flags/settings${scopeQuery(org)}`, body)

// ---- Étiquettes d'un commentaire (réponse : le commentaire, avec ses étiquettes)
export interface FlagSet { key: string; value?: string | null; confidence?: number | null }
/** `none` : « Rien à signaler » (classé sans étiquette) ; `replace` : retire les étiquettes absentes de la liste. */
export const setCommentFlags = (org: number | null, id: number, body: { flags: FlagSet[]; none?: boolean; replace?: boolean }) =>
  send<Comment>('POST', `/api/cm/inbox/comments/${id}/flags${scopeQuery(org)}`, body)
export const removeCommentFlag = (org: number | null, id: number, key: string) =>
  send<Comment>('DELETE', `/api/cm/inbox/comments/${id}/flags/${enc(key)}${scopeQuery(org)}`)
export const confirmCommentFlag = (org: number | null, id: number, key: string) =>
  send<Comment>('POST', `/api/cm/inbox/comments/${id}/flags/${enc(key)}/confirm${scopeQuery(org)}`)
/** Par commentaire : ses étiquettes posées (comme le champ `flags` d'un commentaire), ou l'erreur (`not_found`,
 *  `forbidden`, `own_comment`, `unknown_flag:<clé>`, `feature_off`, `rate_limited`). */
export type FlagBatchResult = { id: number; ok: true; flags: CommentFlag[] } | { id: number; ok: false; error: string }
/** 200 commentaires au plus ; rejouable sans effet de bord. */
export const setCommentFlagsBatch = (org: number | null, items: { id: number; flags: FlagSet[]; none?: boolean }[]) =>
  send<FlagBatchResult[]>('POST', `/api/cm/inbox/comments/flags/batch${scopeQuery(org)}`, { items })

// ---- Résumé (compteur de la vue « Trier », propositions en attente, valeurs les plus demandées)
export interface FlagSummary {
  unclassified: number; proposed: number
  by_flag: { key: string; label: string; color: string; count: number }[]
  top_values: { key: string; value: string; count: number }[]
}
export const getFlagSummary = (s: ScopeArg, days = 30) => call<FlagSummary>(`/api/cm/inbox/flags/summary${scopeQuery(s, { days })}`)
