// Étiquettes des commentaires, lot 1 (docs/CM_FLAGS.md §3 ; api/src/cm/apps/community/flags/router.py) : catalogue du tiroir
// (système, tous mes comptes, comptes et groupes), propositions des routines à valider, réglage « Classer à partir
// du », étiquettes d'un commentaire (poser, retirer, confirmer, en lot) et résumé. `org` désigne le tiroir (null = le
// mien, -N = celui de la personne N) ; pour un commentaire, le serveur retrouve le tiroir à partir du commentaire.
// Règles pures (mode le plus strict, repli, puces, touches 1-9) : ../../core/socle/flags.ts.
import { call, callPage, scopeQuery, send } from '../../lib/http'
import { track } from '../../lib/analytics'
import { UNREAD_EVENT, type RefKey } from '../../lib/api'
import type { KeywordTargets } from '../../core/socle/keyword-targets.ts'
import type { RefKind } from '../../core/socle/references.ts'
import type { Order, ScopeArg } from '../../core/socle/types-accounts.ts'
import type {
  Comment, Conversation, DmMessage, DmPlatform, InboxAccount, KeywordRule, KeywordRuleIn, KeywordSend,
} from '../../core/socle/types-inbox.ts'
import type { Platform } from '../../core/socle/types.ts'
import type { CommentFlag, Flag, FlagKind, FlagStatus, ReplyMode } from '../../core/socle/flags.ts'
export type { CommentFlag, Flag, FlagKind, FlagStatus, ReplyMode } from '../../core/socle/flags.ts'

const q = scopeQuery
const enc = encodeURIComponent

// ---- Catalogue
/** Sans `account` : tout le catalogue du tiroir ; avec : les étiquettes qui s'appliquent à ce compte (« instagram:1 »).
 *  Défaut `status=active` (les proposées viennent en plus pour un administrateur). */
export const getFlags = (org: number | null, opts: { account?: string | null; status?: FlagStatus | 'all' } = {}) =>
  call<Flag[]>(`/api/cm/flags${q(org, { account: opts.account || undefined, status: opts.status })}`)
export interface FlagIn {
  key?: string; label: string; color?: string; kind?: FlagKind; description?: string | null; value_label?: string | null
  reply_mode?: ReplyMode; accounts?: string[]; groups?: number[]
}
export type FlagPatch = Partial<Omit<FlagIn, 'key'>> & { position?: number; status?: 'active' | 'archived' }
/** Administrateur du tiroir : l'étiquette est active tout de suite. `existing` : une étiquette du même nom existait. */
export const createFlag = (org: number | null, body: FlagIn) => send<Flag & { existing?: boolean }>('POST', `/api/cm/flags${q(org)}`, body)
export const updateFlag = (org: number | null, id: number, body: FlagPatch) => send<Flag>('PATCH', `/api/cm/flags/${id}${q(org)}`, body)
export const approveFlag = (org: number | null, id: number) => send<Flag>('POST', `/api/cm/flags/${id}/approve${q(org)}`)
/** Refusée : ses poses sont supprimées et une routine ne peut plus la reproposer. */
export const rejectFlag = (org: number | null, id: number) => send<Flag>('POST', `/api/cm/flags/${id}/reject${q(org)}`)

// ---- « Classer à partir du » (null = tout l'historique)
export interface FlagSettings { default: { classify_since: string | null }; accounts: { account: string; classify_since: string | null }[] }
export const getFlagSettings = (org: number | null) => call<FlagSettings>(`/api/cm/flags/settings${q(org)}`)
/** Sans `account` : le réglage par défaut du tiroir. Relire ensuite avec getFlagSettings. */
export const putFlagSettings = (org: number | null, body: { account?: string; classify_since: string | null }) =>
  send<unknown>('PUT', `/api/cm/flags/settings${q(org)}`, body)

// ---- Étiquettes d'un commentaire (réponse : le commentaire, avec ses étiquettes)
export interface FlagSet { key: string; value?: string | null; confidence?: number | null }
/** `none` : « Rien à signaler » (classé sans étiquette) ; `replace` : retire les étiquettes absentes de la liste. */
export const setCommentFlags = (org: number | null, id: number, body: { flags: FlagSet[]; none?: boolean; replace?: boolean }) =>
  send<Comment>('POST', `/api/cm/inbox/comments/${id}/flags${q(org)}`, body)
export const removeCommentFlag = (org: number | null, id: number, key: string) =>
  send<Comment>('DELETE', `/api/cm/inbox/comments/${id}/flags/${enc(key)}${q(org)}`)
export const confirmCommentFlag = (org: number | null, id: number, key: string) =>
  send<Comment>('POST', `/api/cm/inbox/comments/${id}/flags/${enc(key)}/confirm${q(org)}`)
/** Par commentaire : ses étiquettes posées (comme le champ `flags` d'un commentaire), ou l'erreur (`not_found`,
 *  `forbidden`, `own_comment`, `unknown_flag:<clé>`, `feature_off`, `rate_limited`). */
export type FlagBatchResult = { id: number; ok: true; flags: CommentFlag[] } | { id: number; ok: false; error: string }

// ---- Résumé (compteur de la vue « Trier », propositions en attente, valeurs les plus demandées)
export interface FlagSummary {
  unclassified: number; proposed: number
  by_flag: { key: string; label: string; color: string; count: number }[]
  top_values: { key: string; value: string; count: number }[]
}
export const getFlagSummary = (s: ScopeArg, days = 30) => call<FlagSummary>(`/api/cm/inbox/flags/summary${q(s, { days })}`)

export const markMessagesSeen = (accountId?: number) =>
  send<{ ok: boolean }>('POST', `/api/cm/inbox/messages/seen${accountId != null ? `?account_id=${accountId}` : ''}`)
export const getCommentThread = (org: number | null, id: number) => call<Comment[]>(`/api/cm/inbox/comments/${id}/thread${q(org)}`)
export const getInboxAccounts = (s: ScopeArg) => call<InboxAccount[]>(`/api/cm/inbox/accounts${q(s)}`)
/** Filtres d'étiquettes : `flags` (au moins une de ces clés, séparées par des virgules), `no_flags` (aucune de
 *  celles-ci), `unclassified=1` (à classer), `unconfirmed=1` (une pose d'IA à confirmer). */
export interface FlagFilter { flags?: string; no_flags?: string; unclassified?: '1'; unconfirmed?: '1' }
/** `todo` : pas encore « Traité MCP » (case « Masquer les traités MCP ») ; `done` : traités par un agent. */
export type AgentFilter = 'todo' | 'done'
/** Vidéo qui a des commentaires à traiter (vue « Par vidéo », tri « Un par un ») ; `media` = clé de filtre
 *  (« plateforme:compte:média ») pour getCommentsPage et markCommentsRead. */
export interface InboxVideo {
  media: string; platform: Platform; account_id: number; account_name: string | null; media_id: string; new: number
  last_at: string | null; video_id: number | null; title: string | null; thumbnail_url: string | null; url: string | null; published_at: string | null
}
export const getInboxVideos = (s: ScopeArg, agent?: AgentFilter) => call<InboxVideo[]>(`/api/cm/inbox/videos${q(s, { agent })}`)
/** « Lu » en lot sur le périmètre affiché (comptes où je peux agir) : `ids`, une vidéo (`media`), et `before` = heure du
 *  chargement de la liste (un commentaire arrivé depuis reste à traiter). `filter` : le filtre d'étiquettes du fil
 *  (« Tout marquer comme lu » sur un filtre), envoyé dans le corps et, à l'identique, dans l'adresse. */
export const markCommentsRead = (s: ScopeArg, body: { ids?: number[]; media?: string; before?: string; agent?: AgentFilter } = {}, filter: FlagFilter = {}) =>
  send<{ count: number }>('POST', `/api/cm/inbox/comments/read${q(s, { ...filter })}`, {
    ...body,
    ...(filter.flags ? { flags: filter.flags } : {}), ...(filter.no_flags ? { no_flags: filter.no_flags } : {}),
    ...(filter.unclassified ? { unclassified: true } : {}), ...(filter.unconfirmed ? { unconfirmed: true } : {}),
  })
export const syncInbox = (org: number | null) => send<{ comments: number; notices: string[] }>('POST', `/api/cm/inbox/sync${q(org)}`)
export const commentAction = (org: number | null, id: number, action: 'reply' | 'hide' | 'private-reply' | 'ignore' | 'contacted' | 'reopen', text?: string) =>
  send<Comment>('POST', `/api/cm/comments/${id}/${action}${q(org)}`, text ? { text } : undefined)
    .then(r => { track('commentaire_action', { action }); if (action === 'reply' || action === 'private-reply') track('commentaire_repondu', { prive: action === 'private-reply' }); return r })
export const getRulePeople = (org: number | null, rule_id: number) => call<Comment[]>(`/api/cm/inbox/keyword${q(org, { rule_id })}`)
/** Ce que la règle enverrait maintenant (rien n'est envoyé) : messages rendus, et les commentaires écartés avec leur
 *  raison (missing_reference:<clé> | reply_never | already_sent…, core/socle/references.ts → skipReason). */
export interface KeywordPreview {
  rule_id: number; auto: boolean
  will_send: (Comment & { message: string })[]
  skipped: (Comment & { reason: string })[]
}
export const getKeywordPreview = (org: number | null, id: number) => call<KeywordPreview>(`/api/cm/inbox/keyword-rules/${id}/preview${q(org)}`)
export const getKeywordRules = (org: number | null) => call<KeywordRule[]>(`/api/cm/inbox/keyword-rules${q(org)}`)
export const createKeywordRule = (org: number | null, body: KeywordRuleIn) => send<KeywordRule>('POST', `/api/cm/inbox/keyword-rules${q(org)}`, body)
export const updateKeywordRule = (org: number | null, id: number, body: Partial<KeywordRuleIn>) =>
  send<KeywordRule>('PATCH', `/api/cm/inbox/keyword-rules/${id}${q(org)}`, body)
export const deleteKeywordRule = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/inbox/keyword-rules/${id}${q(org)}`)
/** Comptes et groupes que je peux viser (permission « mots-clés » du partage), capacités par réseau. */
export const getKeywordTargets = (org: number | null) => call<KeywordTargets>(`/api/cm/inbox/keyword-targets${q(org)}`)
export const getKeywordSends = (org: number | null, id: number) => call<KeywordSend[]>(`/api/cm/inbox/keyword-rules/${id}/sends${q(org)}`)
export const createReference = (org: number | null, body: { key: string; label?: string; kind: RefKind; description?: string | null }) =>
  send<RefKey>('POST', `/api/cm/references${q(org)}`, body)
/** Libellé et description seulement : la clé ne change jamais (les messages qui la citent restent valables). */
export const updateReference = (org: number | null, id: number, body: { label?: string; description?: string | null }) =>
  send<RefKey>('PATCH', `/api/cm/references/${id}${q(org)}`, body)
/** 409 reference_in_use {rules} tant qu'un mot-clé la cite. */
export const deleteReference = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/references/${id}${q(org)}`)
/** Messages d'Instagram par défaut (l'API n'attend ?platform= que pour les autres) : valeur par défaut du paramètre
 *  `platform` de l'API des messages, pas une règle d'affichage (même valeur dans mobile/src/lib/api.ts). */
export const DM_DEFAULT: DmPlatform = 'instagram'
const dmq = (platform: DmPlatform) => (platform === DM_DEFAULT ? {} : { platform })
export const getConversations = (org: number | null, accountId: number, platform: DmPlatform = DM_DEFAULT) =>
  call<Conversation[]>(`/api/cm/inbox/conversations${q(org, { ...dmq(platform), account_id: accountId })}`)
export const getConversation = (org: number | null, accountId: number, id: string, platform: DmPlatform = DM_DEFAULT) =>
  call<{ messages: DmMessage[]; can_write: boolean; seen_at?: number | null }>(`/api/cm/inbox/conversations/${encodeURIComponent(id)}${q(org, { ...dmq(platform), account_id: accountId })}`)
/** Le dernier message envoyé (le plus récent « à moi ») a-t-il été lu ? (accusé de lecture Instagram) */
export function seenId(messages: DmMessage[], seenAt?: number | null): string | null {
  const mine = messages[0]       // du plus récent au plus ancien : « Vu » seulement si le dernier message est le mien
  if (!mine?.from_me || !seenAt || !mine.at) return null
  return Date.parse(mine.at.replace(/\+0000$/, 'Z')) / 1000 <= seenAt + 1 ? mine.id : null
}
/** Attente longue (25 s) : rend dès qu'un message privé arrive sur le compte (webhook Meta). */
export const waitDm = (org: number | null, accountId: number, since: number, platform: DmPlatform = DM_DEFAULT) =>
  call<{ at: number; changed: boolean }>(`/api/cm/inbox/wait${q(org, { ...dmq(platform), account_id: accountId, since })}`)
export const sendDm = (org: number | null, accountId: number, id: string, recipient_id: string, text: string, platform: DmPlatform = DM_DEFAULT) =>
  send<{ ok: boolean }>('POST', `/api/cm/inbox/conversations/${encodeURIComponent(id)}/send${q(org, { ...dmq(platform), account_id: accountId })}`, { recipient_id, text })

export const getCommentsPage = (s: ScopeArg, opts: { status?: string; q?: string; sort?: string; order?: Order; cursor?: string | null; videos?: string; media?: string; agent?: AgentFilter
  /** '1' : seulement les comptes aux étiquettes ouvertes ; '0' : seulement les autres. */
  flags_open?: '1' | '0' } & FlagFilter) =>
  callPage<Comment>(`/api/cm/inbox/comments${q(s, { ...opts, limit: 30, cursor: opts.cursor || undefined })}`)

export const refreshUnread = () => { if (typeof window !== 'undefined') window.dispatchEvent(new Event(UNREAD_EVENT)) }
