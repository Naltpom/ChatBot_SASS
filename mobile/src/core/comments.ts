// FICHIER COPIÉ depuis shared/cm-core/comments.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Logique des commentaires, commune au site (components/CommentCard.tsx, KeywordRules.tsx, InboxSort.tsx,
// pages/VideoSheet.tsx) et à l'app (features/insights/CommentCard.tsx, keywords.tsx, logic.ts) : regroupement par
// vidéo, carte mise à jour après une action, message personnalisé, libellé du statut traité, ce qu'une carte permet,
// « Traité MCP », règles de mots-clés. Les libellés et l'ordre des actions restent à chaque écran (le site montre
// tout, l'app une action principale et un menu « … »).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import type { Comment, KeywordRule } from './api-inbox.ts'
import { can, type Platform } from './platforms.ts'
import { agentActionLabel, agentBy } from './references.ts'
import type { CommentStatus } from './types.ts'

// ——— Listes ———

export interface CommentGroup {
  key: string; title: string | null; thumb: string | null; videoId: number | null; url: string | null
  items: Comment[]
  /** Commentaires encore à traiter, et plateformes du groupe (dans l'ordre d'arrivée). */
  fresh: number; platforms: Platform[]
}

/** Regroupe une liste de commentaires par vidéo (plateforme, compte, média), en gardant l'ordre d'arrivée. */
export function byVideo(items: Comment[]): CommentGroup[] {
  const groups: CommentGroup[] = []
  const at = new Map<string, number>()
  for (const c of items) {
    const key = `${c.platform}:${c.account_id}:${c.media_id || '?'}`
    let i = at.get(key)
    if (i === undefined) {
      i = groups.length
      at.set(key, i)
      groups.push({ key, title: c.video_title, thumb: c.video_thumb || null, videoId: c.video_id ?? null, url: c.video_url,
        items: [], fresh: 0, platforms: [] })
    }
    const g = groups[i]
    g.items.push(c)
    if (c.status === 'new') g.fresh++
    if (!g.platforms.includes(c.platform)) g.platforms.push(c.platform)
  }
  return groups
}

/** Applique les commentaires modifiés (null = retiré) puis, pour le filtre « À traiter » (`todo`), ne garde que ceux
 *  qui le sont encore (nouveaux, ou en cours d'envoi par la routine). */
export function applyChanges(items: Comment[], changed: Record<number, Comment | null>, status: string): Comment[] {
  const out = items.map(c => (c.id in changed ? changed[c.id] : c)).filter((c): c is Comment => !!c)
  return status === 'todo' ? out.filter(c => c.status === 'new' || !!c.pending) : out
}

// ——— Carte mise à jour après une action ———
// Les réponses des actions (POST /comments/{id}/…, /flags, /agent-done) rendent le commentaire sans ce que seules
// les listes ajoutent : état du mot-clé (`keyword`, GET /inbox/comments), références de la publication (`video_refs`),
// message rendu et références manquantes de la liste « À contacter » (`message`, `missing_refs`, GET /inbox/keyword).
// On les reprend de la carte d'avant tant qu'ils valent encore, pour que la carte ne retombe pas sur le modèle brut
// ({url_music} non rempli) ni ne perde la ligne « Mot-clé : … ».

/** Champs utiles ici (sous-ensemble de `Comment`). */
export interface MergeableComment {
  status: string
  private_replied_at: string | null
  reply_mode?: string | null
  video_refs?: Record<string, string>
  keyword?: { rule_id: number; state: string } | null
  message?: string | null
  missing_refs?: string[]
}

/** `next` (réponse du serveur) complété par les champs de liste de `prev` qu'il n'a pas. Le message et les références
 *  dépendent seulement de la publication et de la règle : toujours repris. L'état du mot-clé dépend aussi du
 *  commentaire : repris seulement si rien de ce qui le change n'a bougé (statut, réponse privée, mode de réponse des
 *  étiquettes) ; sinon la ligne disparaît plutôt que d'afficher un état périmé. */
export function keepListFields<T extends MergeableComment>(prev: T, next: T): T {
  const out: T = { ...next }
  if (next.video_refs === undefined && prev.video_refs !== undefined) out.video_refs = prev.video_refs
  if (next.message === undefined && prev.message !== undefined) out.message = prev.message
  if (next.missing_refs === undefined && prev.missing_refs !== undefined) out.missing_refs = prev.missing_refs
  const same = next.status === prev.status && !next.private_replied_at === !prev.private_replied_at
    && (next.reply_mode ?? null) === (prev.reply_mode ?? null)
  if (next.keyword === undefined && prev.keyword !== undefined && same) out.keyword = prev.keyword
  return out
}

// ——— Une carte ———

/** Message du mode mot-clé, avec {pseudo} remplacé par @auteur. */
export const personalize = (template: string, author: string | null) => template.replace(/\{pseudo\}/g, author ? `@${author}` : '')

/** Statut « Traité interface » d'un commentaire traité (clé de traduction). `ignored` est « Traité » (nom de cm, et de
 *  l'app : « Marquer comme traité ») ; le site garde « Lu », assorti à son bouton « Lu » / « Marquer comme lu » et à
 *  « Tout marquer comme lu » : il le passe à statusDone (les deux interfaces peuvent différer, Nathan 03/12/2026). */
export const STATUS_LABEL: Readonly<Partial<Record<CommentStatus, string>>> = { replied: 'Répondu', contacted: 'Contacté', hidden: 'Masqué', ignored: 'Traité' }
/** Statut affiché sous une carte traitée (pas pendant un envoi de la routine) : clé de traduction, ou null.
 *  `ignored` : libellé de ce statut dans l'interface qui affiche (le site : « Lu »). */
export const statusDone = (c: Pick<Comment, 'status' | 'pending'>, ignored = STATUS_LABEL.ignored): string | null =>
  (c.status === 'new' || c.pending ? null : c.status === 'ignored' ? ignored ?? null : STATUS_LABEL[c.status] ?? null)

/** Ce qu'une carte permet, d'après le commentaire et le mode « À contacter » d'une règle (`keyword`) :
 *  - `blocked` : une référence du message n'a pas de valeur pour la publication (`missing_refs`) : rien à copier ni à
 *    envoyer ;
 *  - `tooLong` : le serveur n'a aucune variante utilisable sans référence manquante (`message: null`) : message trop
 *    long une fois rempli. `message` absent (serveur plus ancien) : on reste sur le modèle ;
 *  - `canPrivate` : réponse privée possible (permise par le serveur, sinon par la plateforme tant qu'elle n'est pas
 *    faite) et pas déjà « contacté ». L'app la retire aussi quand rien ne peut partir ; le site la garde (la zone de
 *    réponse s'ouvre vide, à écrire soi-même) ;
 *  - `readable` : commentaires lus par l'API (TikTok non) ; plateforme inconnue de ce client : lisible, comme avant ;
 *  - `replyInApp` : répondre dans l'app de la plateforme, par le lien de la vidéo (le libellé est à chaque projet). */
export function commentRules(c: Pick<Comment, 'platform' | 'status' | 'can_private_reply' | 'private_replied_at' | 'missing_refs' | 'message' | 'video_url'>,
  keyword: boolean): { blocked: boolean; tooLong: boolean; canPrivate: boolean; readable: boolean; replyInApp: boolean } {
  const blocked = keyword && !!c.missing_refs?.length
  const tooLong = keyword && c.message === null && !blocked
  const canPrivate = (c.can_private_reply ?? (can(c.platform, 'privateReply') && !c.private_replied_at)) && c.status !== 'contacted'
  const readable = can(c.platform, 'comments', true)
  return { blocked, tooLong, canPrivate, readable, replyInApp: !readable && !!c.video_url }
}

/** Badge « Traité MCP » d'un commentaire (lecture seule) : null tant qu'aucun agent ne l'a traité. Indépendant du
 *  statut de l'interface (« Traité », « Répondu »… : seulement une personne ou cm). `action` : libellé français (clé de
 *  traduction) ; `by` : nom du client, null pour une personne (« human ») ou inconnu. */
export function agentBadge(c: Pick<Comment, 'agent'>): { action: string | null; by: string | null; note: string | null; at: string } | null {
  const a = c.agent
  if (!a || !a.processed_at) return null
  return { action: agentActionLabel(a.action), by: agentBy(a), note: a.note || null, at: a.processed_at }
}

// ——— Règles de mots-clés ———

/** Mots par règle (api : services/cm_keywords.MAX_WORDS) : refusé avant l'envoi. */
export const KEYWORD_MAX_WORDS = 80
/** Longueur d'une variante de message privé, et d'une réponse publique. */
export const KEYWORD_MESSAGE_MAX = 1000
export const KEYWORD_PUBLIC_MAX = 300

/** Mots d'une règle tels qu'écrits (séparés par des virgules, des points-virgules ou des retours à la ligne). */
export const parseWords = (text: string): string[] => text.split(/[,;\n]/).map(w => w.trim()).filter(Boolean)
/** Variantes remplies d'un message (les champs vides sont ignorés). */
export const cleanVariants = (list: readonly string[]): string[] => list.map(x => x.trim()).filter(Boolean)

/** Nom d'une règle (titre, confirmation de suppression…) : ses mots, sinon ses étiquettes (#clé, ou leur nom avec
 *  `flagLabel` : le site lit le catalogue des étiquettes). */
export const ruleName = (r: Pick<KeywordRule, 'words' | 'flags'>, flagLabel: (key: string) => string = k => `#${k}`) =>
  (r.words?.length ? r.words : (r.flags || []).map(flagLabel)).join(', ')

/** Règle avec des réglages que l'app ne sait pas modifier (étiquettes qui déclenchent, une fois par publication, mot
 *  exact) : en lecture seule dans l'app (« à modifier sur le site »), pour qu'elle ne les perde ni ne bloque (une règle
 *  déclenchée par étiquette peut n'avoir aucun mot). Auto et Supprimer restent permis. */
export const ruleWebOnly = (r: Pick<KeywordRule, 'words' | 'flags' | 'per_post' | 'match'>) =>
  !!(r.flags?.length || r.per_post || (r.match && r.match !== 'word') || !r.words?.length)
