// FICHIER COPIÉ depuis shared/cm-core/socle/types-inbox.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { CommentFlag, ReplyMode } from './flags.ts'
import type { KeywordTrigger } from './keyword-targets.ts'
import type { PlatformWith } from './platforms.ts'
import type { CommentAgent } from './references.ts'
import type { Platform } from './types.ts'

export type CommentStatus = 'new' | 'replied' | 'hidden' | 'ignored' | 'contacted'
export interface Conversation { id: string; with: string | null; with_id: string | null; updated_at: string | null; last: string | null; last_from_me: boolean }
export interface DmMessage { id: string; text: string | null; at: string | null; from_me: boolean; from: string | null }
/** Plateformes à messages privés (capacité `dm` du registre commun : Instagram, Pages Facebook). */
export type DmPlatform = PlatformWith<'dm'>

export interface InboxAccount {
  platform: Platform; id: number; name: string | null; new: number; read: boolean; reply: boolean; hide: boolean
  private_reply: boolean; messages: boolean; source: 'api' | 'routine' | null; notice: string | null
  /** Étiquettes ouvertes pour l'espace de ce compte (fonction en bêta ; absent : serveur plus ancien). */
  flags_open?: boolean
}

/** Vidéo qui a des commentaires à traiter (GET /inbox/videos : vue « Par vidéo », tri « Un par un ») ; `media` = clé
 *  de filtre (« plateforme:compte:média ») de GET /inbox/comments et du « Lu » en lot. */
export interface InboxVideo {
  media: string; platform: Platform; account_id: number; account_name: string | null; media_id: string; new: number
  last_at: string | null; video_id: number | null; title: string | null; thumbnail_url: string | null; url: string | null; published_at: string | null
}

export interface Comment {
  id: number; platform: Platform; account_id: number; account_name: string | null; media_id: string | null
  video_title: string | null; video_url: string | null; external_id: string; parent_id: string | null
  author: string | null; text: string | null; like_count: number | null; published_at: string | null
  status: CommentStatus; reply_text: string | null; replied_at: string | null; private_replied_at: string | null
  pending: 'reply' | 'hide' | 'private_reply' | null; error: string | null; profile_url: string | null; dm_url: string | null
  count?: number; can_private_reply?: boolean; video_id?: number | null; video_thumb?: string | null
  /** Étiquettes posées (actives seulement ; vide si la fonction est fermée) : docs/CM_FLAGS.md, cm/src/apps/community/api.ts. */
  flags?: CommentFlag[]
  /** Mode de réponse le plus strict de ses étiquettes (null sans étiquette). */
  reply_mode?: ReplyMode | null
  classified_at?: string | null
  /** Écrit par l'un de mes comptes connectés : jamais d'étiquette. */
  own?: boolean
  /** « Traité MCP » : dernière action d'un agent (jeton de service, MCP) ; null : pas encore. Indépendant de `status`
   *  (« Traité interface », changé seulement par une personne ou par cm). */
  agent?: CommentAgent | null
  /** Références de la publication du commentaire ({url_music: …}). */
  video_refs?: Record<string, string>
  /** Règle de mot-clé qui le concerne et son état (core/socle/references.ts → keywordState). */
  keyword?: { rule_id: number; state: string } | null
  /** Liste « À contacter » d'une règle : message prêt à envoyer (rendu par le serveur), ou null si des références
   *  manquent (`missing_refs`). */
  message?: string | null
  missing_refs?: string[]
}

export interface KeywordRule {
  id: number; words: string[]; messages: string[]; public_replies: string[]; public_replies_new: string[]; accounts: string[]; groups: number[]; auto: boolean
  sent: number; failed: number; last_sent_at: string | null; created_at: string | null
  /** Permission « mots-clés » sur tout ce qu'elle vise (sinon lecture seule) */
  can_edit: boolean
  /** Absents d'un serveur plus ancien : word, [], false. */
  match?: KeywordMatch
  /** Étiquettes qui déclenchent aussi la règle (mots OU étiquette posée). */
  flags?: string[]
  /** Une fois par personne ET par publication (sinon une fois par personne). */
  per_post?: boolean
  /** Références citées par ses messages ({url_music}…). */
  references?: string[]
  /** Absent : les commentaires seulement (core/socle/keyword-targets.ts → ruleTriggers). */
  triggers?: string[]
}

/** `messages` facultatif : une règle peut ne répondre qu'en public ; `triggers` absent d'une modification : gardés. */
export type KeywordRuleIn = Pick<KeywordRule, 'words' | 'public_replies' | 'public_replies_new' | 'auto' | 'accounts' | 'groups'>
  & { match?: KeywordMatch; flags?: string[]; per_post?: boolean; messages?: string[]; triggers?: KeywordTrigger[] }

export interface KeywordSend { id: number; author: string | null; comment_id: number | null; comment: string | null; account: string; sent_at: string; error: string | null
  /** true : jamais écrit avant (message dans ses « demandes de messages ») ; null : inconnu */
  first_contact: boolean | null
  /** Règle « par publication » : le média concerné. */
  scope?: string | null
  /** Absent : commentaire. */
  trigger?: KeywordTrigger }

/** `word` : le mot n'importe où dans le commentaire (mot entier) ; `exact` : le commentaire n'est que ce mot (sans
 *  @mentions, émojis, ponctuation ni « please, svp, merci… »). */
export type KeywordMatch = 'word' | 'exact'
