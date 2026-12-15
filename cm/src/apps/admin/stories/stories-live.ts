// Tickets des user stories (Administration → User stories), sans React (testé dans stories-live.test.ts) : fusion du
// fil d'historique suivi en direct, frise d'une story (événements, commentaires et fichiers entrelacés par date),
// contrôle d'un fichier avant l'envoi (mêmes règles que l'API : api/src/cm/apps/admin/user_stories/service.py).
import type { StoryComment, StoryEvent, StoryMedia, UserStoryDetail } from '../../../lib/admin-public-api.ts'

/** Suivi en direct : une relecture toutes les 5 s tant que l'onglet est visible. */
export const LIVE_POLL_MS = 5000
export const FEED_PAGE = 50
/** Suivi : pages de 100 (l'API rend les 100 PREMIERS après le curseur ; page pleine = il en reste, on redemande). */
export const FOLLOW_PAGE = 100
/** Pages enchaînées au plus par relecture (le reste attend la relecture suivante, sans trou). */
export const FOLLOW_MAX_PAGES = 10
/** Recouvrement relu à chaque fois : un événement numéroté avant un autre peut être commité après lui (deux
 *  écritures simultanées) ; on relit les derniers numéros et on écarte les doublons par `id`. */
export const FOLLOW_OVERLAP = 20
export const MAX_MEDIA_BYTES = 10 * 1024 * 1024
/** Extensions acceptées par l'API (le contenu est revérifié par elle). */
export const MEDIA_EXTS = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'svg', 'pdf', 'mmd', 'txt'] as const
export const MEDIA_ACCEPT = '.png,.jpg,.jpeg,.webp,.gif,.svg,.pdf,.mmd,.txt,image/png,image/jpeg,image/webp,image/gif,image/svg+xml,application/pdf'

const time = (iso: string) => new Date(iso).getTime() || 0

/** Plus récent d'abord (date, puis numéro), comme l'API. */
export function byNewest(a: StoryEvent, b: StoryEvent): number {
  return time(b.created_at) - time(a.created_at) || b.id - a.id
}

/** Ajoute des événements au fil sans doublon (même numéro : la version reçue en dernier gagne). */
export function mergeEvents(prev: StoryEvent[], incoming: StoryEvent[]): StoryEvent[] {
  const seen = new Map<number, StoryEvent>()
  for (const e of prev) seen.set(e.id, e)
  for (const e of incoming) seen.set(e.id, e)
  return [...seen.values()].sort(byNewest)
}

/** Plus grand numéro d'événement (0 pour un fil vide) : point de reprise du suivi (`after_id`). */
export const lastEventId = (events: StoryEvent[]) => events.reduce((m, e) => Math.max(m, e.id), 0)
/** Plus petit numéro (null pour un fil vide) : page plus ancienne (`before_id`). */
export const firstEventId = (events: StoryEvent[]) => (events.length ? events.reduce((m, e) => Math.min(m, e.id), Infinity) : null)

/** Point de départ d'une relecture du suivi (`after_id`) : le dernier reçu moins le recouvrement. */
export const followFrom = (last: number) => Math.max(0, last - FOLLOW_OVERLAP)

/** Événements pas encore vus (ceux du recouvrement déjà reçus sont écartés). */
export const unseen = (events: StoryEvent[], seen: Set<number>) => events.filter(e => !seen.has(e.id))

/** Numéros des stories touchées par des événements (pour relire une story ouverte). */
export const touchedStories = (events: StoryEvent[]) => [...new Set(events.map(e => e.story_ref))]

export type TimelineEntry =
  | { type: 'event'; at: string; key: string; event: StoryEvent }
  | { type: 'comment'; at: string; key: string; comment: StoryComment; media: StoryMedia[] }
  | { type: 'media'; at: string; key: string; media: StoryMedia }

/** Frise d'une story, du plus ancien au plus récent. Les commentaires et les fichiers présents s'affichent eux-mêmes :
 *  leurs événements « comment » et « media added » ne sont pas répétés (un ajout dont le fichier a été retiré depuis
 *  reste visible, avec son retrait). Un fichier lié à un commentaire s'affiche dans ce commentaire. */
export function timeline(d: Pick<UserStoryDetail, 'comments' | 'media' | 'history'>): TimelineEntry[] {
  const commentIds = new Set(d.comments.map(c => c.id))
  const present = new Map<string, number>()
  for (const m of d.media) present.set(m.filename, (present.get(m.filename) || 0) + 1)
  // Un fichier présent correspond au DERNIER ajout de ce nom (l'événement ne porte que le nom) : on remonte
  // l'historique du plus récent au plus ancien. Fichier retiré puis renvoyé sous le même nom : le 1er ajout et son
  // retrait restent visibles, le 2e ajout est montré par sa vignette.
  const hidden = new Set<number>()
  for (let i = d.history.length - 1; i >= 0; i--) {
    const e = d.history[i]
    const n = e.kind === 'media' && e.field === 'added' && e.new_value ? present.get(e.new_value) : undefined
    if (e.new_value && n) {
      present.set(e.new_value, n - 1)
      hidden.add(e.id)
    }
  }
  const out: TimelineEntry[] = []
  for (const e of d.history) {
    if (e.kind === 'comment' || hidden.has(e.id)) continue
    out.push({ type: 'event', at: e.created_at, key: `e${e.id}`, event: e })
  }
  for (const c of d.comments) {
    out.push({ type: 'comment', at: c.created_at, key: `c${c.id}`, comment: c, media: d.media.filter(m => m.comment_id === c.id) })
  }
  for (const m of d.media) {
    if (m.comment_id && commentIds.has(m.comment_id)) continue
    out.push({ type: 'media', at: m.created_at, key: `m${m.id}`, media: m })
  }
  const rank = { event: 0, comment: 1, media: 2 }
  return out.sort((a, b) => time(a.at) - time(b.at) || rank[a.type] - rank[b.type] || a.key.localeCompare(b.key, 'en', { numeric: true }))
}

export const extOf = (name: string) => (name.includes('.') ? (name.split('.').pop() ?? '').toLowerCase() : '')

/** Problème d'un fichier avant l'envoi : null s'il peut partir. */
export function fileProblem(name: string, size: number): 'type' | 'size' | 'empty' | null {
  if (!(MEDIA_EXTS as readonly string[]).includes(extOf(name))) return 'type'
  if (size <= 0) return 'empty'
  if (size > MAX_MEDIA_BYTES) return 'size'
  return null
}

/** Aperçu possible dans la page (image matricielle ou SVG affiché par <img>, donc sans script). */
export const previewable = (name: string) => ['png', 'jpg', 'jpeg', 'webp', 'gif', 'svg'].includes(extOf(name))

/** Taille lisible : [valeur, unité] (o, Ko, Mo). */
export function sizeParts(bytes: number): [string, 'o' | 'Ko' | 'Mo'] {
  if (bytes < 1024) return [String(bytes), 'o']
  if (bytes < 1024 * 1024) return [String(Math.round(bytes / 1024)), 'Ko']
  return [(bytes / 1024 / 1024).toFixed(1).replace(/\.0$/, ''), 'Mo']
}

/** Extrait d'un texte sur une ligne (commentaire dans le fil). */
export function excerpt(text: string | null | undefined, max = 140): string {
  const one = (text || '').replaceAll(/\s+/g, ' ').trim()
  return one.length > max ? `${one.slice(0, max - 1)}…` : one
}

/** Champs de la rédaction d'une story (formulaire). */
export interface StoryForm { title: string; story: string; details: string; area: string; status: string; priority: string }
const FORM_KEYS = ['title', 'story', 'details', 'area', 'status', 'priority'] as const

/** Story changée ailleurs (Claude, un autre onglet) pendant qu'on la rédige : chaque champ que la personne n'a pas
 *  touché (encore égal à l'ancienne version du serveur) prend la nouvelle valeur ; un champ modifié reste le sien.
 *  `conflicts` : champs modifiés ici ET changés ailleurs (à signaler). */
export function followForm<T extends StoryForm>(cur: T, before: T, after: T): { next: T; conflicts: (keyof StoryForm)[] } {
  const next = { ...cur }
  const conflicts: (keyof StoryForm)[] = []
  for (const k of FORM_KEYS) {
    if (cur[k] === before[k]) next[k] = after[k]
    else if (after[k] !== before[k] && after[k] !== cur[k]) conflicts.push(k)
  }
  return { next, conflicts }
}

/** Champs à envoyer pour enregistrer : seulement ceux qui diffèrent de la dernière version du serveur (un PATCH
 *  complet remettrait l'état ou la priorité que Claude vient de changer). Détails et domaine vides → null. */
export function changedFields(form: StoryForm, server: StoryForm): Partial<Record<keyof StoryForm, string | null>> {
  const norm = (x: StoryForm) => ({ ...x, details: x.details || null, area: x.area.trim() || null })
  const a = norm(form), b = norm(server)
  const out: Partial<Record<keyof StoryForm, string | null>> = {}
  for (const k of FORM_KEYS) if (a[k] !== b[k]) out[k] = a[k]
  return out
}
