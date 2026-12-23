// Calculs sans interface des commentaires (testés avec Node) : regroupement par vidéo, modifications appliquées,
// actions d'un commentaire, badge « Traité MCP ». Jamais d'import de react-native ici.
import type { Comment, CommentStatus, Platform } from '../../../lib/api'
import { appPlatform, can } from '../../../lib/platforms.ts'
import { agentActionLabel, agentBy } from '../../../core/socle/references.ts'

export interface CommentGroup {
  key: string; title: string | null; thumb: string | null; videoId: number | null; url: string | null
  items: Comment[]; fresh: number; platforms: Platform[]
}

/** Regroupe une liste de commentaires par vidéo, en gardant l'ordre d'arrivée. */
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

/** Applique les commentaires modifiés (null = retiré) puis le filtre « À traiter ». */
export function applyChanges(items: Comment[], changed: Record<number, Comment | null>, status: string): Comment[] {
  const out = items.map(c => (c.id in changed ? changed[c.id] : c)).filter((c): c is Comment => !!c)
  return status === 'todo' ? out.filter(c => c.status === 'new' || !!c.pending) : out
}

export const STATUS_DONE: Partial<Record<CommentStatus, string>> = { replied: 'Répondu', contacted: 'Contacté', hidden: 'Masqué', ignored: 'Traité' }

/** Message du mode mot-clé, où {pseudo} devient @auteur. */
export const personalize = (template: string, author: string | null) => template.replaceAll('{pseudo}', author ? `@${author}` : '')

/** Interlocuteur d'une conversation privée : @pseudo sur Instagram, nom affiché sur Messenger (Page Facebook). */
export const dmName = (who: string | null | undefined, platform?: string | null) =>
  !who ? '' : appPlatform(platform)?.dm?.handle === 'name' ? who : `@${who.replace(/^@/, '')}`

// ——— « Traité MCP » ———

/** Badge « Traité MCP » d'un commentaire (lecture seule) : null tant qu'aucun agent ne l'a traité. Indépendant du
 *  statut de l'interface (« Traité », « Répondu »… : seulement une personne ou cm). `action` : libellé français (clé de
 *  traduction) ; `by` : nom du client, null pour une personne (« human ») ou inconnu. */
export function agentBadge(c: Pick<Comment, 'agent'>): { action: string | null; by: string | null; note: string | null; at: string } | null {
  const a = c.agent
  if (!a || !a.processed_at) return null
  return { action: agentActionLabel(a.action), by: agentBy(a), note: a.note || null, at: a.processed_at }
}

export type CommentActionId = 'reply' | 'private' | 'tiktok' | 'copy' | 'dm' | 'hide' | 'done' | 'reopen' | 'profile'
export interface CommentAction { id: CommentActionId; label: string; danger?: boolean }

/** Action principale (un seul bouton visible) et actions du menu « … » d'un commentaire. */
export function commentActions(c: Comment, keyword: boolean): { main: CommentAction | null; more: CommentAction[] } {
  // Capacités du registre partagé : réponse privée (repli), commentaires lisibles par l'API (sinon : répondre dans
  // l'app de la plateforme, action « tiktok » ; plateforme inconnue de l'app : réponse possible).
  // Mode mot-clé : une référence du message sans valeur (missing_refs) bloque l'envoi et la copie ; `message: null`
  // (serveur récent, champ présent) aussi : aucune variante utilisable, même sans référence manquante (message trop
  // long une fois rempli). `message` absent (serveur plus ancien) : repli sur le modèle.
  const blocked = keyword && (!!c.missing_refs?.length || c.message === null)
  const canPrivate = (c.can_private_reply ?? (can(c.platform, 'privateReply') && !c.private_replied_at)) && c.status !== 'contacted' && !blocked
  const api = can(c.platform, 'comments', true), inApp = appPlatform(c.platform)?.replyInApp
  const all: CommentAction[] = []
  if (api && c.status !== 'replied' && !keyword) all.push({ id: 'reply', label: 'Répondre' })
  if (canPrivate) all.push({ id: 'private', label: 'Réponse privée' })
  if (inApp && c.video_url) all.push({ id: 'tiktok', label: inApp })
  if (keyword && !blocked) all.push({ id: 'copy', label: 'Copier le message' })
  if (keyword && c.dm_url) all.push({ id: 'dm', label: 'Écrire sur Instagram' })
  if (c.status === 'new' && api) all.push({ id: 'hide', label: 'Masquer le commentaire', danger: true })
  if (c.status === 'new') all.push({ id: 'done', label: keyword ? 'Marquer comme contacté' : 'Marquer comme traité' })
  if (c.status !== 'new') all.push({ id: 'reopen', label: 'Remettre à traiter' })
  if (c.profile_url) all.push({ id: 'profile', label: 'Ouvrir le profil' })
  const mainIds: CommentActionId[] = keyword ? ['private', 'copy'] : ['reply', 'tiktok', 'private']
  const main = all.find(a => mainIds.includes(a.id)) || null
  return { main, more: all.filter(a => a !== main) }
}

// ——— Un par un ———

/** Où en est la file « Un par un » : vidéo courante (`vi`), curseur de sa page suivante, `started` une fois sa
 *  première page lue (curseur null ensuite = vidéo finie), `done` quand toutes les vidéos sont lues. */
export interface OneByOneSource { vi: number; cursor: string | null; started: boolean; done: boolean }
export const oneByOneStart = (videos: number): OneByOneSource => ({ vi: 0, cursor: null, started: false, done: videos === 0 })

/** Suite de la file : vidéo après vidéo (dans l'ordre reçu), une page à la fois, jusqu'à trouver des commentaires
 *  encore à traiter (ni traités, ni en cours d'envoi) ou la fin. Fait avancer `src`. */
export async function loadOneByOne(src: OneByOneSource, medias: string[],
  page: (media: string, cursor: string | null) => Promise<{ items: Comment[]; next: string | null }>): Promise<Comment[]> {
  while (!src.done) {
    const media = medias[src.vi]
    if (media === undefined) { src.done = true; break }
    if (src.started && !src.cursor) { src.vi++; src.started = false; continue }
    const p = await page(media, src.cursor)
    src.started = true; src.cursor = p.next
    if (!p.next && src.vi === medias.length - 1) src.done = true
    const fresh = p.items.filter(c => c.status === 'new' && !c.pending)
    if (fresh.length) return fresh
  }
  return []
}
