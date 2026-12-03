// FICHIER COPIÉ depuis shared/cm-core/planning-calendar.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Planning : logique pure du calendrier, commune au site (cm/src/pages/Planning.tsx, PlanningParts.tsx) et à l'app
// (mobile/src/features/planning/calendar.ts) : état d'un élément (publiée, programmée, échec) et sa pastille, filtre
// d'état à choix multiple, regroupement des cartes, titre court, groupe de comptes d'une carte, résumé de la période.
// Les fonctions lisent un type structurel minimal (CalendarItemLike) : l'élément du calendrier de chaque projet
// (CalendarItem d'api-planning.ts) y entre tel quel, et les fonctions rendent le même type qu'elles reçoivent.
// L'affichage propre à chaque projet (résumé à droite d'une ligne, note sous la ligne, libellé accessible) reste dans
// le projet. Les libellés sont des clés FRANÇAISES passées à `t` par l'écran (anglais : dictionnaire commun).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { dayKey } from './dates.ts'
import { can } from './platforms.ts'

/** Élément du calendrier tel que ces règles le lisent : vidéo relevée (`kind: 'video'`, avec ses vues) ou cible
 *  (`kind: 'target'`, avec son état, sa publication, ses options d'essai). */
export interface CalendarItemLike {
  kind: 'target' | 'video'; id: number; at: string; platform: string; account_id: number
  status?: string; post_id?: number; group?: string; title?: string | null; views?: number | null
  variant_of?: number | null; options?: Record<string, unknown> | null
}

// --- états ---
export type State = 'done' | 'planned' | 'failed'
/** Style de la pastille d'une plateforme : plein, pointillé, rouge, orange pointillé (brouillon TikTok) ou à publier
 *  à la main. */
export type Pill = State | 'draft' | 'manual'
/** Pas encore publiée : une cible qui n'est pas PUBLISHED (brouillon TikTok compris : encore à publier dans l'app). */
export const isPlanned = (i: CalendarItemLike) => i.kind === 'target' && i.status !== 'PUBLISHED'
export const stateOf = (i: CalendarItemLike): State => (i.kind === 'video' ? 'done' : i.status === 'FAILED' ? 'failed' : isPlanned(i) ? 'planned' : 'done')
// MANUAL : à publier à la main (publication programmée coupée pour la plateforme, Administration → Diffusion).
export const pillOf = (i: CalendarItemLike): Pill =>
  (i.kind === 'target' && i.status === 'INBOX' ? 'draft' : i.kind === 'target' && i.status === 'MANUAL' ? 'manual' : stateOf(i))
export const STATE_LABEL: Record<State, string> = { done: 'Publiée', planned: 'Programmée', failed: 'Échec' }
export const PILL_LABEL: Record<Pill, string> = { done: 'publiée', planned: 'programmée', failed: 'échec', draft: 'brouillon TikTok', manual: 'à publier à la main' }
/** Clé unique d'un élément (une vidéo et une cible peuvent avoir le même id). */
export const itemKey = (i: CalendarItemLike) => `${i.kind}-${i.id}`
/** À faire par la personne : échec, brouillon TikTok, ou à publier à la main. */
export const needsAction = (i: CalendarItemLike) => i.kind === 'target' && (i.status === 'FAILED' || i.status === 'INBOX' || i.status === 'MANUAL')

/** Titre lisible : 1re ligne, sans les hashtags de fin, 80 caractères au plus. */
export function shortTitle(t: string | null | undefined): string {
  const first = (t || '').split('\n').map(x => x.trim()).find(Boolean) || ''
  const clean = first.replace(/(\s#[^\s#]+)+\s*$/, '').trim() || first
  return clean.length > 80 ? `${clean.slice(0, 79).trimEnd()}…` : clean
}

// --- filtres ---
/** Filtres du planning : annulées masquées, plateformes, publié / programmé. */
export function filterItems<I extends CalendarItemLike>(list: readonly I[], platforms: readonly string[] = [], kind: 'all' | 'done' | 'planned' = 'all'): I[] {
  return list
    .filter(i => !(i.kind === 'target' && i.status === 'CANCELLED'))
    .filter(i => !platforms.length || platforms.includes(i.platform))
    .filter(i => kind === 'all' || (kind === 'planned' ? isPlanned(i) : !isPlanned(i)))
}

/** Filtre d'état du planning, à choix multiple (aucun coché = tout ; une publication correspond si l'une de ses
 *  plateformes correspond à l'un des choix). Choix qui ne se recouvrent pas pour une même plateforme :
 *  failed = échec ; inapp = brouillon TikTok ou publication à finir à la main (dans l'app de la plateforme) ;
 *  done = publiée (vidéo relevée ou cible PUBLISHED) ; planned = programmée ou en cours d'envoi (rien à faire). */
export type StatusChoice = 'failed' | 'inapp' | 'done' | 'planned'
/** `action` (= failed + inapp) et `all` restent acceptés (ancien filtre à choix unique de l'app). */
export type StatusFilter = 'all' | 'action' | StatusChoice
export const STATUS_CHOICES: readonly StatusChoice[] = ['failed', 'inapp', 'done', 'planned']
export const STATUS_CHOICE_LABEL: Record<StatusChoice, string> = {
  failed: 'Échec', inapp: 'À finir dans l’app', done: 'Publié', planned: 'Non publié',
}
/** Les annulées ne sont dans aucun choix « non publié » (le site les retire déjà de la liste ; l'app les garde). */
export function matchesStatus(i: CalendarItemLike, f: StatusFilter): boolean {
  if (f === 'all') return true
  if (f === 'action') return needsAction(i)
  if (f === 'failed') return i.kind === 'target' && i.status === 'FAILED'
  if (f === 'inapp') return i.kind === 'target' && (i.status === 'INBOX' || i.status === 'MANUAL')
  if (f === 'done') return !isPlanned(i)
  return isPlanned(i) && !needsAction(i) && !(i.kind === 'target' && i.status === 'CANCELLED')
}
/** Garde les publications dont au moins une plateforme correspond à l'un des filtres (toutes ses plateformes restent
 *  affichées). Liste vide ou « all » : tout. */
export function filterByStatus<I extends CalendarItemLike>(list: I[], f: StatusFilter | readonly StatusFilter[]): I[] {
  const fs = (Array.isArray(f) ? f : [f]) as readonly StatusFilter[]
  if (!fs.length || fs.includes('all')) return list
  const keyOf = (i: I) => i.group || itemKey(i)
  const hit = new Set(list.filter(i => fs.some(x => matchesStatus(i, x))).map(keyOf))
  return list.filter(i => hit.has(keyOf(i)))
}
/** Choix gardés sur l'appareil, dans l'ordre de STATUS_CHOICES, sans doublon ni valeur inconnue. Anciennes valeurs
 *  traduites : `action` (filtre à choix unique) = échec + à finir dans l'app ; `app` = `inapp` (identifiant que le
 *  site gardait dans cm.planning.status.v3 avant la mise en commun). */
export function statusChoices(values: readonly unknown[]): StatusChoice[] {
  const out = new Set<StatusChoice>()
  for (const v of values) {
    const p = typeof v === 'string' ? v.trim() : ''
    if (p === 'action') { out.add('failed'); out.add('inapp') }
    else if (p === 'app') out.add('inapp')
    else if ((STATUS_CHOICES as readonly string[]).includes(p)) out.add(p as StatusChoice)
  }
  return STATUS_CHOICES.filter(x => out.has(x))
}
/** Filtre gardé en texte (app : liste séparée par des virgules ; ancienne valeur unique comprise). */
export const parseStatusFilter = (raw: string | null | undefined): StatusChoice[] => statusChoices((raw || '').split(','))

// --- regroupement ---
/** Une vidéo au même moment sur plusieurs plateformes = un seul groupe (une ligne, une carte). */
export interface PlanGroup<I extends CalendarItemLike = CalendarItemLike> { key: string; items: I[]; at: string; title: string | null }

/** Version d'un Reel d'essai Instagram : les versions d'une même publication restent sur une seule ligne. */
export const isTrial = (x: CalendarItemLike) => x.kind === 'target' && (x.variant_of != null || !!(x.options as { trial?: unknown } | null | undefined)?.trial)
/** Version d'essai sur une plateforme qui en a (capacité `trials` du registre : Instagram) : compteur « essai ×n » et
 *  versions repliées sur une carte (site). */
export const isTrialItem = (x: CalendarItemLike) => isTrial(x) && can(x.platform, 'trials')

/** Regroupe : même publication (ou même titre le même jour, 6 h d'écart au plus), jamais deux fois le même compte
 *  (sauf les versions d'un Reel d'essai). */
export function groupItems<I extends CalendarItemLike>(list: readonly I[]): PlanGroup<I>[] {
  const out: PlanGroup<I>[] = []
  const at = new Map<string, number>()
  for (const i of [...list].sort((a, b) => a.at.localeCompare(b.at))) {
    const base = i.group || itemKey(i)
    let k = base, n = at.get(k), round = 0
    while (n !== undefined && (out[n].items.some(x => x.platform === i.platform && x.account_id === i.account_id && !(isTrial(x) && isTrial(i)))
           || (base.startsWith('t') && Math.abs(new Date(i.at).getTime() - new Date(out[n].at).getTime()) > 6 * 3600e3))) {
      k = `${base}#${++round}`; n = at.get(k)
    }
    if (n === undefined) { at.set(k, out.length); out.push({ key: k, items: [i], at: i.at, title: i.title || null }) }
    else { const g = out[n]; g.items.push(i); if (!g.title && i.title) g.title = i.title }
  }
  return out.sort((a, b) => a.at.localeCompare(b.at))
}

/** Numéro de la publication Chapote d'un groupe (clé « p123 » ou cible), sinon null (vidéo publiée ailleurs). */
export function postIdOf(g: { key: string; items: readonly CalendarItemLike[] }): number | null {
  const m = /^p(\d+)/.exec(g.key)
  if (m) return Number(m[1])
  const t = g.items.find(i => i.kind === 'target')
  return t?.post_id ?? null
}

/** Groupe de comptes de la publication (le premier trouvé) : couleur de la carte. */
export function groupOf<G extends { accounts: readonly { platform: string; id: number }[] }>(items: readonly CalendarItemLike[], groups: readonly G[]): G | null {
  return groups.find(g => items.some(i => g.accounts.some(a => a.platform === i.platform && a.id === i.account_id))) || null
}

// --- jours et résumés ---
/** Éléments rangés par jour local (AAAA-MM-JJ). */
export function byDay<I extends CalendarItemLike>(list: readonly I[]): Map<string, I[]> {
  const m = new Map<string, I[]>()
  for (const i of list) { const k = dayKey(new Date(i.at)); const l = m.get(k); if (l) l.push(i); else m.set(k, [i]) }
  return m
}
/** Résumé de la période : publiées, vues (des vidéos relevées), programmées. */
export function periodSummary(items: readonly CalendarItemLike[]): { done: number; planned: number; views: number } {
  const done = items.filter(i => !isPlanned(i))
  return {
    done: done.length,
    planned: items.length - done.length,
    views: done.reduce((s, i) => s + (i.kind === 'video' ? i.views || 0 : 0), 0),
  }
}
/** Résultats de recherche par jour, le plus récent d'abord. */
export function searchSections<I extends CalendarItemLike>(list: readonly I[]): { day: string; groups: PlanGroup<I>[] }[] {
  return [...byDay(list).entries()].sort((a, b) => b[0].localeCompare(a[0])).map(([day, l]) => ({ day, groups: groupItems(l) }))
}

/** Tous les libellés (clés françaises) de ce module : i18n-en.test.ts vérifie qu'ils ont leur anglais commun. */
export const CALENDAR_TEXTS: readonly string[] = [
  ...Object.values(STATE_LABEL), ...Object.values(PILL_LABEL), ...Object.values(STATUS_CHOICE_LABEL),
]
