// Planning : logique pure (testée avec node --test). États, pastilles, filtres, regroupement, titre court, groupe et
// résumés : communs avec le site (core/planning-calendar.ts, copie de shared/cm-core), réexportés pour les écrans.
// Restent ici les dates de la bande des 7 jours, l'ouverture d'une ligne et les textes de la ligne (propres à l'app).
// Seuls imports à l'exécution : le module commun (core/, importé avec son extension .ts) ; le reste n'est que des
// types : le fichier se lit tel quel par Node.
import type { CalendarItem, Platform } from '../../lib/api'
import { addDays, dayKey, startOfWeek } from '../../core/dates.ts'
import { pillOf, postIdOf, stateOf, type PlanGroup as CorePlanGroup } from '../../core/planning-calendar.ts'

export {
  byDay, filterByStatus, filterItems, groupItems, groupOf, isTrial, parseStatusFilter, periodSummary, PILL_LABEL, pillOf, postIdOf,
  searchSections, shortTitle, STATE_LABEL, stateOf, STATUS_CHOICE_LABEL, STATUS_CHOICES,
} from '../../core/planning-calendar.ts'
export type { Pill, StatusFilter } from '../../core/planning-calendar.ts'
export type TargetItem = Extract<CalendarItem, { kind: 'target' }>
export type VideoItem = Extract<CalendarItem, { kind: 'video' }>

/** Une vidéo au même moment sur plusieurs plateformes = un seul groupe (une ligne). */
export type PlanGroup = CorePlanGroup<CalendarItem>

// --- dates (heure locale) ---
// dayKey, addDays et startOfWeek : règles communes au site (core/dates.ts), réexportées pour les écrans du planning.
export { addDays, dayKey, startOfWeek }
export const fromKey = (k: string) => new Date(`${k}T12:00:00`)
export const shiftKey = (k: string, n: number) => dayKey(addDays(fromKey(k), n))
/** Les 7 jours (lundi → dimanche) de la semaine du jour `k`. */
export const weekKeys = (k: string) => { const s = startOfWeek(fromKey(k)); return Array.from({ length: 7 }, (_, i) => dayKey(addDays(s, i))) }
/** Période chargée pour le jour `k` : sa semaine entière (la bande des 7 jours a ses points). */
export function weekRange(k: string): [Date, Date] {
  const s = startOfWeek(fromKey(k))
  return [s, addDays(s, 7)]
}
/** Recherche : environ un an en arrière et six mois devant (comme le site). */
export function searchRange(now = new Date()): [Date, Date] {
  return [addDays(now, -365), addDays(now, 180)]
}

/** Où ouvre une ligne : la fiche de publication, sinon la fiche vidéo. */
export function openTarget(g: PlanGroup): { pathname: '/post/[id]' | '/video/[id]'; id: string } | null {
  const post = postIdOf(g)
  if (post) return { pathname: '/post/[id]', id: String(post) }
  const v = g.items.find(i => i.kind === 'video')
  return v ? { pathname: '/video/[id]', id: String(v.id) } : null
}

/** Résumé d'une ligne (à droite) : échecs, « à publier » (TikTok, à la main), ou vues. Rien pour une publication
 *  simplement programmée : la place va au titre et aux logos. */
export function rowSide(g: PlanGroup, fmt: (n: number) => string = String): { text: string; err: boolean; views?: string } {
  const states = g.items.map(stateOf)
  const failed = states.filter(s => s === 'failed').length
  if (failed) return { text: `${failed} échec${failed > 1 ? 's' : ''}`, err: true }
  if (states.every(s => s === 'planned')) return { text: g.items.some(i => pillOf(i) === 'draft' || pillOf(i) === 'manual') ? 'à publier' : '', err: false }
  const views = g.items.reduce((s, i) => s + (i.kind === 'video' ? i.views || 0 : 0), 0)
  // Vues : affichées en œil + nombre dans la colonne de droite (pas de texte « vues »).
  return views ? { text: '', err: false, views: fmt(views) } : { text: '', err: false }
}

/** Petite note sous la ligne : raison de l'échec, ou brouillon TikTok à publier. */
export function rowNote(g: PlanGroup, label: (p: Platform) => string): { text: string; tone: 'danger' | 'warn' } | null {
  const failed = g.items.find(i => i.kind === 'target' && i.status === 'FAILED') as TargetItem | undefined
  if (failed) return { text: `${label(failed.platform)} : ${failed.error_message || 'échec de la publication'}`, tone: 'danger' }
  if (g.items.some(i => i.kind === 'target' && i.status === 'INBOX')) return { text: 'Brouillon dans l’app TikTok : à publier', tone: 'warn' }
  if (g.items.some(i => i.kind === 'target' && i.status === 'MANUAL')) return { text: 'À publier à la main', tone: 'warn' }
  return null
}
