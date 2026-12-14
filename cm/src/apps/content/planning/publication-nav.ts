// Passage d'une fiche Publication du planning à la publication précédente ou suivante : liste figée à l'ouverture,
// flèches, touches ← → et glisser.
import { listPosition, type SwipeDirection } from '../../../core/apps/content/planning/planning-nav.ts'

/** Place de la fiche dans la liste affichée derrière elle ; `prev` / `next` absents au bord de la liste. */
export interface SheetNav { index: number; total: number; prev: (() => void) | null; next: (() => void) | null }

/** Liste figée à l'ouverture de `opened` : celle affichée, sinon (publication introuvable) la publication seule. */
export function frozenList<G extends { key: string; at: string }>(shown: readonly G[], opened: G): { list: G[]; current: G } {
  const current = shown.find(x => x.key === opened.key && x.at === opened.at)
  return current ? { list: [...shown], current } : { list: [opened], current: opened }
}

/** Publications affichées derrière la fiche, dans l'ordre : les résultats d'une recherche en cours (jours dans l'ordre
 *  de `results`), sinon les 7 jours de la vue Semaine, sinon le jour choisi (Jour, Agenda, Mois). `group` regroupe les
 *  éléments d'un jour en publications. */
export function shownGroupsOf<I, G>(x: {
  search: string; view: string; results: readonly (readonly [string, I[]])[]
  weekDays: readonly string[]; byDay: ReadonlyMap<string, I[]>; selected: string; group: (list: I[]) => G[]
}): G[] {
  if (x.search) return x.results.flatMap(([, list]) => x.group(list))
  const day = (k: string) => x.group(x.byDay.get(k) || [])
  return x.view === 'week' ? x.weekDays.flatMap(day) : day(x.selected)
}

/** Navigation de la fiche ouverte sur `current` ; `show` ouvre une autre publication de la même liste. */
export function navOf<G>(list: readonly G[], current: G, show: (g: G) => void): SheetNav | undefined {
  const p = listPosition(list, current)
  if (!p) return undefined
  const to = (g: G | null) => (g === null ? null : () => show(g))
  return { index: p.index, total: p.total, prev: to(p.prev), next: to(p.next) }
}

/** Zones qui gardent leur propre glisser horizontal (carrousel, lecteur, hashtags, aperçu, tableau des essais). */
export const SWIPE_OWNERS = '.pv-track, video, audio, .tags-line, .pub-aside, .trial-scroll'
/** Zones où ← → font défiler leur contenu. */
const KEY_OWNERS = '.trial-scroll'
const OWN_ARROW_TAGS = new Set(['INPUT', 'TEXTAREA', 'SELECT', 'VIDEO', 'AUDIO'])

export interface NavKeyEvent { key: string; altKey: boolean; ctrlKey: boolean; metaKey: boolean; defaultPrevented: boolean; target: unknown }

function ownsArrows(target: unknown): boolean {
  if (typeof target !== 'object' || target === null) return false
  const el = target as { tagName?: unknown; isContentEditable?: unknown; closest?: unknown }
  if (el.isContentEditable === true) return true
  if (typeof el.tagName === 'string' && OWN_ARROW_TAGS.has(el.tagName.toUpperCase())) return true
  return typeof el.closest === 'function' && !!el.closest.call(target, KEY_OWNERS)
}

/** Sens demandé par une touche dans la fiche : ← précédente, → suivante. `null` pour un champ de saisie, un lecteur,
 *  une touche déjà prise (carrousel, visionneuse : `defaultPrevented`) ou avec Alt, Ctrl ou Meta. */
export function keyDirection(e: NavKeyEvent): SwipeDirection | null {
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return null
  if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || ownsArrows(e.target)) return null
  return e.key === 'ArrowRight' ? 'next' : 'prev'
}
