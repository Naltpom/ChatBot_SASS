// FICHIER COPIÉ depuis shared/cm-core/api-inbox.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Boîte de réception : comptes, commentaires, réponses automatiques par mot-clé, références des publications, messages
// privés (Instagram, Messenger des Pages Facebook). Types des réponses et appels, communs au site (cm/src/api.ts) et à
// l'app (mobile/src/lib/api.ts) : chaque projet passe son transport (`inboxCalls({ call, callPage })`) et ne garde
// que les appels dont il a besoin (le fil d'un commentaire, les vues « Par vidéo », le « Lu » en lot, l'aperçu d'une
// règle et les références ne servent qu'au site). Restent dans chaque projet : la relecture du compteur de l'onglet
// (événement du site), les étiquettes (cm/src/api/etiquettes.ts). Contrats : api/src/routers/cm_inbox.py,
// cm_keywords.py, cm_references.py. Logique des cartes de commentaires : comments.ts.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, scopeQuery as q, type Order, type ScopeArg, type Transport } from './api-base.ts'
import type { CommentFlag, ReplyMode } from './flags.ts'
import { isPlatformWith, platformsWhere, type Platform, type PlatformWith } from './platforms.ts'
import type { CommentAgent, RefKind } from './references.ts'
import type { CommentStatus } from './types.ts'

/** Compte de la boîte de réception, avec ce que l'API sait y faire (lire, répondre, masquer, réponse privée,
 *  messages) et le nombre de nouveaux commentaires. */
export interface InboxAccount {
  platform: Platform; id: number; name: string | null; new: number; read: boolean; reply: boolean; hide: boolean
  private_reply: boolean; messages: boolean; source: 'api' | 'routine' | null; notice: string | null
  /** Étiquettes ouvertes pour l'espace de ce compte (fonction en bêta ; absent : serveur plus ancien). */
  flags_open?: boolean
}

export interface Comment {
  id: number; platform: Platform; account_id: number; account_name: string | null; media_id: string | null
  video_title: string | null; video_url: string | null; external_id: string; parent_id: string | null
  author: string | null; text: string | null; like_count: number | null; published_at: string | null
  status: CommentStatus; reply_text: string | null; replied_at: string | null; private_replied_at: string | null
  pending: 'reply' | 'hide' | 'private_reply' | null; error: string | null; profile_url: string | null; dm_url: string | null
  count?: number; can_private_reply?: boolean; video_id?: number | null; video_thumb?: string | null
  /** Étiquettes posées (actives seulement ; vide si la fonction est fermée) : docs/CM_FLAGS.md. */
  flags?: CommentFlag[]
  /** Mode de réponse le plus strict de ses étiquettes (null sans étiquette). */
  reply_mode?: ReplyMode | null
  classified_at?: string | null
  /** Écrit par l'un de mes comptes connectés : jamais d'étiquette. */
  own?: boolean
  /** « Traité MCP » : dernière action d'un agent (jeton de service, MCP) ; null : pas encore ; absent : serveur plus
   *  ancien. Indépendant de `status` (« Traité interface », changé seulement par une personne ou par cm). */
  agent?: CommentAgent | null
  /** Références de la publication du commentaire ({url_music: …}). */
  video_refs?: Record<string, string>
  /** Règle de mot-clé qui le concerne et son état (will_send, queued, sent, missing_reference:<clé>… :
   *  references.ts → keywordState). */
  keyword?: { rule_id: number; state: string } | null
  /** Liste « À contacter » d'une règle (GET /inbox/keyword?rule_id=) : message prêt à envoyer, rendu par le serveur
   *  (pseudo, références), ou null si rien ne peut partir ; `missing_refs` : références sans valeur pour la publication. */
  message?: string | null
  missing_refs?: string[]
}
export type { CommentStatus }

/** Filtres d'étiquettes : `flags` (au moins une de ces clés, séparées par des virgules), `no_flags` (aucune de
 *  celles-ci), `unclassified=1` (à classer), `unconfirmed=1` (une pose d'IA à confirmer). */
export interface FlagFilter { flags?: string; no_flags?: string; unclassified?: '1'; unconfirmed?: '1' }
/** `todo` : pas encore « Traité MCP » (case « Masquer les traités MCP ») ; `done` : traités par un agent. */
export type AgentFilter = 'todo' | 'done'
/** Options de la liste des commentaires. L'app n'envoie que les premières (statut, recherche, tri, vidéos). */
export type CommentsQuery = {
  status?: string; q?: string; sort?: string; order?: Order; cursor?: string | null; videos?: string; media?: string; agent?: AgentFilter
  /** '1' : seulement les comptes aux étiquettes ouvertes ; '0' : seulement les autres. */
  flags_open?: '1' | '0'
} & FlagFilter

/** Vidéo qui a des commentaires à traiter (vue « Par vidéo », tri « Un par un ») ; `media` = clé de filtre
 *  (« plateforme:compte:média ») pour getCommentsPage et markCommentsRead. */
export interface InboxVideo {
  media: string; platform: Platform; account_id: number; account_name: string | null; media_id: string; new: number
  last_at: string | null; video_id: number | null; title: string | null; thumbnail_url: string | null; url: string | null; published_at: string | null
}

// Réponses automatiques par mot-clé : variantes tirées au hasard, une fois par personne ; comptes et groupes visés
// toujours choisis.
/** `word` : le mot n'importe où dans le commentaire (mot entier) ; `exact` : le commentaire n'est que ce mot (sans
 *  @mentions, émojis, ponctuation ni « please, svp, merci… »). */
export type KeywordMatch = 'word' | 'exact'
export interface KeywordRule {
  id: number; words: string[]; messages: string[]; public_replies: string[]; public_replies_new: string[]; accounts: string[]; groups: number[]; auto: boolean
  sent: number; failed: number; last_sent_at: string | null; created_at: string | null
  /** Permission « mots-clés » sur tout ce qu'elle vise (sinon lecture seule) */
  can_edit: boolean
  /** Absents d'un serveur plus ancien : word, [], false. L'app ne les modifie pas (règle en lecture seule,
   *  comments.ts → ruleWebOnly). */
  match?: KeywordMatch
  /** Étiquettes qui déclenchent aussi la règle (mots OU étiquette posée). */
  flags?: string[]
  /** Une fois par personne ET par publication (sinon une fois par personne). */
  per_post?: boolean
  /** Références citées par ses messages ({url_music}…). */
  references?: string[]
}
/** Création ou modification d'une règle ; `match`, `flags` et `per_post` ne sont envoyés que par le site. */
export type KeywordRuleIn = Pick<KeywordRule, 'words' | 'messages' | 'public_replies' | 'public_replies_new' | 'auto' | 'accounts' | 'groups'>
  & { match?: KeywordMatch; flags?: string[]; per_post?: boolean }
export interface KeywordSend {
  id: number; author: string | null; comment_id: number | null; comment: string | null; account: string; sent_at: string; error: string | null
  /** true : jamais écrit avant (message dans ses « demandes de messages ») ; null : inconnu */
  first_contact: boolean | null
  /** Règle « par publication » : le média concerné. */
  scope?: string | null
}
/** Ce que la règle enverrait maintenant (rien n'est envoyé) : messages rendus, et les commentaires écartés avec leur
 *  raison (missing_reference:<clé> | reply_never | already_sent…, references.ts → skipReason). */
export interface KeywordPreview {
  rule_id: number; auto: boolean
  will_send: (Comment & { message: string })[]
  skipped: (Comment & { reason: string })[]
}

/** Références des publications (docs/CM.md « Références ») : une clé du tiroir, une valeur par publication. */
export interface RefKey {
  id: number; key: string; label: string; kind: RefKind; description: string | null
  /** Mots-clés dont un message cite {key} (suppression refusée tant qu'il y en a). */
  used_by_rules: number[]
  /** Publications du tiroir sans valeur. */
  missing_count: number; created_at?: string | null
}

export interface Conversation { id: string; with: string | null; with_id: string | null; updated_at: string | null; last: string | null; last_from_me: boolean }
export interface DmMessage { id: string; text: string | null; at: string | null; from_me: boolean; from: string | null }
/** Plateformes à messages privés (capacité `dm` du registre commun : Instagram, Pages Facebook). */
export type DmPlatform = PlatformWith<'dm'>
/** Messages d'Instagram par défaut : valeur par défaut du paramètre `platform` de l'API des messages, pas une règle
 *  d'affichage. */
export const DM_DEFAULT: DmPlatform = 'instagram'
export const DM_PLATFORMS = platformsWhere(d => d.dm) as DmPlatform[]
export const isDmPlatform = (p: Platform): p is DmPlatform => isPlatformWith(p, 'dm')
/** Paramètre `platform` des messages : l'API n'attend ?platform= que pour les autres qu'Instagram (règle du site ;
 *  l'app l'envoyait toujours, le serveur accepte les deux). */
export const dmQuery = (platform: DmPlatform): { platform?: DmPlatform } => (platform === DM_DEFAULT ? {} : { platform })

/** Le dernier message envoyé (le plus récent « à moi ») a-t-il été lu ? (accusé de lecture Instagram) */
export function seenId(messages: DmMessage[], seenAt?: number | null): string | null {
  const mine = messages[0]       // du plus récent au plus ancien : « Vu » seulement si le dernier message est le mien
  if (!mine?.from_me || !seenAt || !mine.at) return null
  return Date.parse(mine.at.replace(/\+0000$/, 'Z')) / 1000 <= seenAt + 1 ? mine.id : null
}

export type CommentActionPath = 'reply' | 'hide' | 'private-reply' | 'ignore' | 'contacted' | 'reopen'

/** Appels de la boîte de réception, sur le transport du projet. */
export function inboxCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    /** Compteur de l'onglet Commentaires ; `off` = réglages de notifications coupés (« messages », « instagram:9:comments »…). */
    getUnread: (off?: string[]) =>
      t.call<{ comments: number; messages: number; total: number }>(`/api/cm/inbox/unread${off && off.length ? `?off=${encodeURIComponent(off.join(','))}` : ''}`),
    markMessagesSeen: (accountId?: number) =>
      send<{ ok: boolean }>('POST', `/api/cm/inbox/messages/seen${accountId != null ? `?account_id=${accountId}` : ''}`),
    getInboxAccounts: (s: ScopeArg) => t.call<InboxAccount[]>(`/api/cm/inbox/accounts${q(s)}`),
    getCommentsPage: (s: ScopeArg, opts: CommentsQuery) =>
      t.callPage<Comment>(`/api/cm/inbox/comments${q(s, { ...opts, limit: 30, cursor: opts.cursor || undefined })}`),
    /** Le commentaire d'origine d'une réponse et ses autres réponses. */
    getCommentThread: (org: number | null, id: number) => t.call<Comment[]>(`/api/cm/inbox/comments/${id}/thread${q(org)}`),
    getInboxVideos: (s: ScopeArg, agent?: AgentFilter) => t.call<InboxVideo[]>(`/api/cm/inbox/videos${q(s, { agent })}`),
    /** « Lu » en lot sur le périmètre affiché (comptes où je peux agir) : `ids`, une vidéo (`media`), et `before` =
     *  heure du chargement de la liste (un commentaire arrivé depuis reste à traiter). `filter` : le filtre
     *  d'étiquettes du fil (« Tout marquer comme lu » sur un filtre), envoyé dans le corps et, à l'identique, dans
     *  l'adresse. */
    markCommentsRead: (s: ScopeArg, body: { ids?: number[]; media?: string; before?: string; agent?: AgentFilter } = {}, filter: FlagFilter = {}) =>
      send<{ count: number }>('POST', `/api/cm/inbox/comments/read${q(s, { ...filter })}`, {
        ...body,
        ...(filter.flags ? { flags: filter.flags } : {}), ...(filter.no_flags ? { no_flags: filter.no_flags } : {}),
        ...(filter.unclassified ? { unclassified: true } : {}), ...(filter.unconfirmed ? { unconfirmed: true } : {}),
      }),
    syncInbox: (org: number | null) => send<{ comments: number; notices: string[] }>('POST', `/api/cm/inbox/sync${q(org)}`),
    commentAction: (org: number | null, id: number, action: CommentActionPath, text?: string) =>
      send<Comment>('POST', `/api/cm/comments/${id}/${action}${q(org)}`, text ? { text } : undefined),
    getKeyword: (s: ScopeArg, word: string) => t.call<Comment[]>(`/api/cm/inbox/keyword${q(s, { word })}`),
    /** Liste « À contacter » d'une règle (messages rendus par le serveur). */
    getRulePeople: (org: number | null, rule_id: number) => t.call<Comment[]>(`/api/cm/inbox/keyword${q(org, { rule_id })}`),

    // Règles de mots-clés.
    getKeywordRules: (org: number | null) => t.call<KeywordRule[]>(`/api/cm/inbox/keyword-rules${q(org)}`),
    /** Comptes et groupes que je peux viser (permission « mots-clés » du partage). */
    getKeywordTargets: (org: number | null) => t.call<{ accounts: string[]; groups: number[] }>(`/api/cm/inbox/keyword-targets${q(org)}`),
    createKeywordRule: (org: number | null, body: KeywordRuleIn) => send<KeywordRule>('POST', `/api/cm/inbox/keyword-rules${q(org)}`, body),
    updateKeywordRule: (org: number | null, id: number, body: Partial<KeywordRuleIn>) =>
      send<KeywordRule>('PATCH', `/api/cm/inbox/keyword-rules/${id}${q(org)}`, body),
    deleteKeywordRule: (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/inbox/keyword-rules/${id}${q(org)}`),
    getKeywordSends: (org: number | null, id: number) => t.call<KeywordSend[]>(`/api/cm/inbox/keyword-rules/${id}/sends${q(org)}`),
    getKeywordPreview: (org: number | null, id: number) => t.call<KeywordPreview>(`/api/cm/inbox/keyword-rules/${id}/preview${q(org)}`),

    // Références des publications.
    getReferences: (org: number | null) => t.call<RefKey[]>(`/api/cm/references${q(org)}`),
    createReference: (org: number | null, body: { key: string; label?: string; kind: RefKind; description?: string | null }) =>
      send<RefKey>('POST', `/api/cm/references${q(org)}`, body),
    /** Libellé et description seulement : la clé ne change jamais (les messages qui la citent restent valables). */
    updateReference: (org: number | null, id: number, body: { label?: string; description?: string | null }) =>
      send<RefKey>('PATCH', `/api/cm/references/${id}${q(org)}`, body),
    /** 409 reference_in_use {rules} tant qu'un mot-clé la cite. */
    deleteReference: (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/references/${id}${q(org)}`),

    // Messages privés (Instagram par défaut, Messenger d'une Page Facebook).
    getConversations: (org: number | null, accountId: number, platform: DmPlatform = DM_DEFAULT) =>
      t.call<Conversation[]>(`/api/cm/inbox/conversations${q(org, { ...dmQuery(platform), account_id: accountId })}`),
    getConversation: (org: number | null, accountId: number, id: string, platform: DmPlatform = DM_DEFAULT) =>
      t.call<{ messages: DmMessage[]; can_write: boolean; seen_at?: number | null }>(
        `/api/cm/inbox/conversations/${encodeURIComponent(id)}${q(org, { ...dmQuery(platform), account_id: accountId })}`),
    /** Attente longue (25 s) : rend dès qu'un message privé arrive sur le compte (webhook Meta). */
    waitDm: (org: number | null, accountId: number, since: number, platform: DmPlatform = DM_DEFAULT) =>
      t.call<{ at: number; changed: boolean }>(`/api/cm/inbox/wait${q(org, { ...dmQuery(platform), account_id: accountId, since })}`),
    sendDm: (org: number | null, accountId: number, id: string, recipient_id: string, text: string, platform: DmPlatform = DM_DEFAULT) =>
      send<{ ok: boolean }>('POST', `/api/cm/inbox/conversations/${encodeURIComponent(id)}/send${q(org, { ...dmQuery(platform), account_id: accountId })}`, { recipient_id, text }),
  }
}
