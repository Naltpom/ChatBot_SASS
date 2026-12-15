// Menu d'actions d'une carte du planning (appui long) et nature d'une carte : ce qui est propre à l'app, PUR (testé
// avec Node). La logique commune avec le site (actions, confirmations, étapes, messages, aperçu par nature) est dans
// ../../core/planning-actions.ts (copie de shared/cm-core/socle/planning-actions.ts) ; l'écran est dans PlanMenu.tsx.
import type { Account, CalendarItem } from '../../../lib/api'
import type { IconName } from '../../../ui/icons'
import {
  mediaPreview, planningActions, subjectFromItems,
  type ActionRights, type PlanningAction, type PlanningActionId, type PlanningSubject, type Step,
} from '../../../core/socle/planning-actions.ts'
import { mediaRemovedState } from '../../../core/socle/post-preview.ts'

/** Fonctions d'API qui font les étapes (lib/api : cancelTarget, publishNow, publishedByHand, deletePost, holdPost,
 *  removePublished, removeVideo). */
export interface StepApi {
  cancelTarget: (id: number) => Promise<unknown>
  publishNow: (id: number) => Promise<unknown>
  publishedByHand: (id: number) => Promise<unknown>
  deletePost: (id: number, onlyTargets?: readonly number[]) => Promise<unknown>
  /** Mettre en brouillon : POST /posts/{id}/hold?only_targets=… */
  holdPost: (id: number, onlyTargets?: readonly number[]) => Promise<unknown>
  removePublished: (targetId: number) => Promise<unknown>
  removeVideo: (videoId: number) => Promise<unknown>
}
/** `exec` de runSteps : une étape → l'appel d'API correspondant (« marquer publiée » sans lien : corps {}). */
export const execWith = (api: StepApi) => (s: Step): Promise<unknown> =>
  s.op === 'cancel' ? api.cancelTarget(s.id)
    : s.op === 'publishNow' ? api.publishNow(s.id)
      : s.op === 'publishedByHand' ? api.publishedByHand(s.id)
        : s.op === 'removePublished' ? api.removePublished(s.id)
          : s.op === 'removeVideo' ? api.removeVideo(s.id)
            : s.op === 'hold' ? api.holdPost(s.id, s.targets ?? [])
              : api.deletePost(s.id, s.targets ?? [])

/** Droits : rôle (useRole().canEdit) et rôle sur chaque compte (useSession().accounts[].role ; inconnu : admin,
 *  le serveur revérifie). */
export function rightsOf(canEdit: boolean, accounts: readonly Pick<Account, 'platform' | 'id' | 'role'>[]): ActionRights {
  return { canEdit, canEditAccount: (p, id) => (accounts.find(a => a.platform === p && a.id === id)?.role ?? 'admin') !== 'viewer' }
}

/** Carte du planning (PlanGroup de calendar.ts). */
interface RowLike { key: string; items: readonly CalendarItem[] }

/** Sujet et actions d'une carte, tout de suite (sans relire la publication). `openable` : la carte s'ouvre
 *  (openTarget ≠ null). */
export function rowMenu(g: RowLike, rights: ActionRights, openable = true): { subject: PlanningSubject; actions: PlanningAction[] } {
  const subject = subjectFromItems(g.items, g.key)
  return { subject, actions: planningActions(subject, rights, { openable }) }
}
/** Cible d'une carte du planning (élément « target » de GET /calendar). */
type TargetLike = Extract<CalendarItem, { kind: 'target' }>
const failedMine = (g: RowLike, rights: ActionRights): TargetLike[] =>
  g.items.filter((i): i is TargetLike => i.kind === 'target' && i.status === 'FAILED' && !!i.can_retry
    && rights.canEdit && (rights.canEditAccount ? rights.canEditAccount(i.platform, i.account_id) : true))
/** « Relancer » est propre à l'app (le module commun ne le propose pas) : cibles en échec de la carte qu'on peut
 *  relancer (POST /targets/{id}/retry), dans l'ordre de la carte. Fichier retiré du stockage : rien à renvoyer. */
export function retryTargets(g: RowLike, rights: ActionRights): TargetLike[] {
  return failedMine(g, rights).filter(i => i.media_removed == null)
}
/** Cibles en échec dont le fichier a été retiré du stockage : « Relancer » montré grisé, avec son motif. */
export function retryBlocked(g: RowLike, rights: ActionRights): TargetLike[] {
  return failedMine(g, rights).filter(i => i.media_removed != null)
}
export const RETRY_LABEL = 'Relancer'
/** Relance chaque cible ; la première erreur arrête la suite (le message du serveur est rendu tel quel). */
export async function retryAll(targets: readonly Pick<TargetLike, 'id' | 'platform'>[], retry: (id: number) => Promise<unknown>):
  Promise<{ done: string[]; error: string | null }> {
  const done: string[] = []
  for (const x of targets) {
    try { await retry(x.id) } catch (e) { return { done, error: (e as Error).message } }
    if (!done.includes(x.platform)) done.push(x.platform)
  }
  return { done, error: null }
}

/** Le menu a-t-il autre chose que « Ouvrir » ? Sinon l'appui long ouvre la fiche, sans feuille à une ligne. */
export const hasMore = (actions: readonly PlanningAction[]) => actions.some(a => a.id !== 'open')

/** Icône de chaque action de la feuille. */
export const MENU_ICON: Record<PlanningActionId, IconName> = { open: 'right', publishNow: 'bolt', markPublished: 'check', hold: 'clock', remove: 'close' }

/** Nature d'une carte (post_kind des éléments, donné par GET /calendar) ; null : inconnue (vidéo par défaut). */
export function rowKind(g: RowLike): { kind: string; itemCount: number | null } | null {
  const i = g.items.find(x => x.post_kind)
  return i?.post_kind ? { kind: i.post_kind, itemCount: i.item_count ?? null } : null
}
/** Marque de nature d'une carte (clé française « Image », « Texte », « Carrousel · {n} éléments ») ; null pour une
 *  vidéo ou une nature inconnue : jamais d'icône vidéo sur une image ou un texte. */
export function rowBadge(g: RowLike): { key: string; n: number | null } | null {
  const k = rowKind(g)
  if (!k) return null
  const badge = mediaPreview({ kind: k.kind, itemCount: k.itemCount }).badge
  return badge ? { key: badge, n: k.itemCount } : null
}
/** Marque « Média supprimé » d'une carte (clé française) : une de ses cibles a perdu son fichier ; null sinon. */
export function rowRemoved(g: RowLike): string | null {
  const i = g.items.find(x => x.kind === 'target' && x.media_removed != null)
  return i?.kind === 'target' ? mediaRemovedState({ media_removed: i.media_removed })?.label ?? null : null
}
/** Toutes les cartes sont des vidéos (nature vidéo ou inconnue) : on compte des « vidéos », sinon des « publications ». */
export const allVideos = (gs: readonly RowLike[]) => gs.every(g => { const k = rowKind(g)?.kind; return !k || k === 'video' })
/** Clé du nombre de cartes d'un jour (« {n} vidéos » / « {n} publications »). */
export function countKey(n: number, videos: boolean): string {
  if (videos) return n > 1 ? '{n} vidéos' : '{n} vidéo'
  return n > 1 ? '{n} publications' : '{n} publication'
}

/** Textes de l'interface du menu et de l'affichage par nature, passés à t() hors littéral (vérifiés par menu.test.ts). */
export const MENU_UI_TEXTS: readonly string[] = [
  '{n} vidéos', '{n} vidéo', '{n} publications', '{n} publication', RETRY_LABEL, 'Relance lancée : {platforms}.',
]
