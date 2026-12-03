// Menu d'actions d'une carte du planning (appui long) et nature d'une carte : ce qui est propre à l'app, PUR (testé
// avec Node). La logique commune avec le site (actions, confirmations, étapes et leurs appels (execWith), droits
// (rightsOf), « autre chose qu'Ouvrir » (hasMoreThanOpen), marque de nature (kindBadge), messages) est dans
// ../../core/planning-actions.ts (copie de shared/cm-core/planning-actions.ts) ; l'écran est dans PlanMenu.tsx.
import type { CalendarItem } from '../../lib/api'
import type { IconName } from '../../ui/icons'
import {
  planningActions, subjectFromItems, type ActionRights, type PlanningAction, type PlanningActionId, type PlanningSubject,
} from '../../core/planning-actions.ts'

/** Carte du planning (PlanGroup de calendar.ts). */
interface RowLike { key: string; items: readonly CalendarItem[] }

/** Sujet et actions d'une carte, tout de suite (sans relire la publication). `openable` : la carte s'ouvre
 *  (openTarget ≠ null). */
export function rowMenu(g: RowLike, rights: ActionRights, openable = true): { subject: PlanningSubject; actions: PlanningAction[] } {
  const subject = subjectFromItems(g.items, g.key)
  return { subject, actions: planningActions(subject, rights, { openable }) }
}
/** Icône de chaque action de la feuille. */
export const MENU_ICON: Record<PlanningActionId, IconName> = { open: 'right', publishNow: 'bolt', markPublished: 'check', hold: 'clock', remove: 'close' }

/** Nature d'une carte (post_kind des éléments, donné par GET /calendar) ; null : inconnue (vidéo par défaut). */
export function rowKind(g: RowLike): { kind: string; itemCount: number | null } | null {
  const i = g.items.find(x => x.post_kind)
  return i?.post_kind ? { kind: i.post_kind, itemCount: i.item_count ?? null } : null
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
  '{n} vidéos', '{n} vidéo', '{n} publications', '{n} publication',
]
