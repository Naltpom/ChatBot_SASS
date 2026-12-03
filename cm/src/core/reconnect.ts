// FICHIER COPIÉ depuis shared/cm-core/reconnect.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Reconnexion en lot (page ou écran Comptes, à partir de 50 comptes) : logique pure, commune au site et à l'app.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici : chaque projet garde sa file dans son
// stockage (site : sessionStorage, synchrone, cm/src/pages/reconnect-store.ts ; app : AsyncStorage, asynchrone,
// mobile/src/features/accounts/reconnect-store.ts) et la relit avec parseQueue.
//
// Reconnecter un compte passe par la page d'autorisation de sa plateforme. On enchaîne donc les comptes choisis :
// la page de la plateforme s'ouvre pour le premier ; au retour (site : pages/Callback.tsx ; app : app/oauth-return.tsx,
// ou connexion finie dans le navigateur, vue à la relecture des comptes), on passe au suivant, avec « Compte 3 sur 12
// — Passer / Arrêter ». La file survit aux allers-retours chez la plateforme (même si Android ferme l'app
// entre-temps) ; au-delà de RECONNECT_TTL sans mouvement, elle est oubliée.
//
// Une autorisation par compte, sans regroupement possible : chaque plateforme ne rend qu'UN compte par connexion
// (TikTok : le compte connecté ; Google : la chaîne choisie sur son écran, lue par channels?mine=true ;
// Instagram : le compte professionnel connecté ; Threads : le profil connecté ; Facebook : les Pages cochées sur
// l'écran de choix de Chapote (page web de retour, aussi pour l'app), le retour compte pour la Page attendue si elle
// en fait partie). Les comptes d'une même plateforme se suivent, pour rester sur la même page de connexion.
//
// Comptes écartés dès le départ, avec une explication : ceux que je ne peux pas reconnecter (seul leur propriétaire
// le peut : can_reconnect faux) et ceux qui sont déjà à jour.
// Ordre de la file et plateformes acceptées à la relecture : celles du registre partagé.
import { PLATFORM_IDS as PLATFORMS, type Platform } from './platforms.ts'
import { fold } from './text.ts'

export const RECONNECT_KEY = 'cm.comptes.reconnect'
export const RECONNECT_TTL = 2 * 3600_000

export interface QueueAccount {
  platform: Platform; id: number; org_id?: number | null; name?: string | null; username?: string | null; handle?: string | null
  needs_reconnect?: boolean; missing_scopes?: string[]; owner?: string | null
}
export interface QueueItem { platform: Platform; id: number; org_id: number | null; name: string }
export type Outcome = 'done' | 'skipped'
/** Ce qui s'est passé au dernier retour : un autre compte a été connecté, la connexion a échoué, ou rien n'a changé.
 *  Tant qu'une note est là, on n'ouvre pas tout seul le compte suivant : la personne réessaie ou passe. */
export type Note = 'other' | 'failed' | 'unchanged'
export interface ReconnectQueue {
  v: 1
  items: QueueItem[]
  results: Record<string, Outcome>
  /** Compte dont la page d'autorisation a été ouverte, retour pas encore vu. */
  pending: string | null
  note: Note | null
  /** Comptes écartés parce que seul leur propriétaire peut les reconnecter (montrés dans le suivi). */
  blocked: { name: string; owner: string | null }[]
  touched: number
}

export const itemKey = (a: { platform: Platform; id: number }) => `${a.platform}:${a.id}`
const label = (a: QueueAccount) => a.name || a.username || a.handle || ''
/** À reconnecter : connexion expirée, ou nouvelles permissions à donner. */
export const needsReconnect = (a: QueueAccount) => !!a.needs_reconnect || (a.missing_scopes?.length ?? 0) > 0

/** File à partir des comptes choisis (`keys`, ou null : « Tous les comptes à reconnecter »). `can` : la personne
 *  peut-elle relancer la connexion de ce compte (canReconnect). Rend la file (null s'il n'y a rien à faire) et les
 *  comptes écartés. */
export function planReconnect<A extends QueueAccount>(accounts: A[], keys: ReadonlySet<string> | null, can: (a: A) => boolean, now: number): {
  queue: ReconnectQueue | null; notAllowed: A[]; upToDate: A[]
} {
  const picked = accounts.filter(a => (keys ? keys.has(itemKey(a)) : needsReconnect(a)))
  const upToDate = picked.filter(a => !needsReconnect(a))
  const notAllowed = picked.filter(a => needsReconnect(a) && !can(a))
  const todo = picked.filter(a => needsReconnect(a) && can(a))
    .sort((x, y) => PLATFORMS.indexOf(x.platform) - PLATFORMS.indexOf(y.platform) || fold(label(x)).localeCompare(fold(label(y))) || x.id - y.id)
  const queue: ReconnectQueue | null = todo.length ? {
    v: 1, items: todo.map(a => ({ platform: a.platform, id: a.id, org_id: a.org_id ?? null, name: label(a) })),
    results: {}, pending: null, note: null, blocked: notAllowed.map(a => ({ name: label(a), owner: a.owner ?? null })), touched: now,
  } : null
  return { queue, notAllowed, upToDate }
}

/** Compte à reconnecter maintenant : le premier sans résultat (null : terminé). */
export function current(q: ReconnectQueue): QueueItem | null {
  return q.items.find(i => !q.results[itemKey(i)]) ?? null
}

export function progress(q: ReconnectQueue): { index: number; total: number; done: number; skipped: number } {
  const r = Object.values(q.results)
  const done = r.filter(x => x === 'done').length, skipped = r.filter(x => x === 'skipped').length
  return { index: Math.min(done + skipped + 1, q.items.length), total: q.items.length, done, skipped }
}

export const finished = (q: ReconnectQueue) => current(q) === null

/** Ouvrir tout de suite (après un compte réussi ou passé) ; pas quand le dernier retour demande une décision. */
export const shouldAutoOpen = (q: ReconnectQueue) => !finished(q) && q.pending === null && q.note === null

const touch = (q: ReconnectQueue, now: number, patch: Partial<ReconnectQueue>): ReconnectQueue => ({ ...q, ...patch, touched: now })

/** La page d'autorisation du compte courant s'ouvre. */
export function launch(q: ReconnectQueue, now: number): ReconnectQueue {
  const c = current(q)
  return touch(q, now, { pending: c ? itemKey(c) : null, note: null })
}

/** « Passer » : le compte courant est laissé de côté. */
export function skip(q: ReconnectQueue, now: number): ReconnectQueue {
  const c = current(q)
  if (!c) return q
  return touch(q, now, { results: { ...q.results, [itemKey(c)]: 'skipped' }, pending: null, note: null })
}

/** Retour réussi de la plateforme avec ce compte : coché s'il est dans la file (même si ce n'est pas le compte
 *  attendu) ; sinon note « other » (la personne s'est connectée à un autre compte). */
export function recordReturn(q: ReconnectQueue, platform: Platform, accountId: number | null | undefined, now: number): ReconnectQueue {
  const k = accountId != null ? `${platform}:${accountId}` : null
  const inQueue = k != null && q.items.some(i => itemKey(i) === k)
  if (!inQueue) return touch(q, now, { pending: null, note: 'other' })
  const results = q.results[k!] ? q.results : { ...q.results, [k!]: 'done' as Outcome }
  const stillWaiting = q.pending !== null && q.pending !== k && !results[q.pending]
  return touch(q, now, { results, pending: null, note: stillWaiting ? 'other' : null })
}

/** Retour en erreur (refus, compte d'un autre…) : on attend la décision de la personne. */
export function recordFailure(q: ReconnectQueue, now: number): ReconnectQueue {
  return touch(q, now, { pending: null, note: 'failed' })
}

/** Après relecture des comptes : ceux qui n'ont plus rien à faire sont cochés « fait » (reconnectés ailleurs, ou
 *  connexion finie dans le navigateur plutôt que dans l'app), ceux qui ont disparu « passé ». `returned` : on revient
 *  de la page de la plateforme ; si le compte attendu n'a pas changé, note « unchanged ». */
export function syncQueue(q: ReconnectQueue, accounts: QueueAccount[], returned: boolean, now: number): ReconnectQueue {
  const byKey = new Map(accounts.map(a => [itemKey(a), a]))
  const before = current(q)
  const results = { ...q.results }
  let changed = false
  for (const i of q.items) {
    const k = itemKey(i)
    if (results[k]) continue
    const a = byKey.get(k)
    if (!a) { results[k] = 'skipped'; changed = true } else if (!needsReconnect(a)) { results[k] = 'done'; changed = true }
  }
  let { pending, note } = q
  if (pending && results[pending]) { pending = null; note = null } else if (pending && returned) { pending = null; note = 'unchanged' }
  // Le compte en cours est réglé : la note (qui parlait de lui) ne vaut plus pour le suivant.
  if (before && results[itemKey(before)] && !pending) note = null
  if (!changed && pending === q.pending && note === q.note) return q
  return touch(q, now, { results, pending, note })
}

/** Lecture de la file gardée : null si absente, abîmée ou trop vieille. */
export function parseQueue(raw: string | null | undefined, now: number): ReconnectQueue | null {
  if (!raw) return null
  try {
    const q = JSON.parse(raw) as ReconnectQueue
    if (!q || q.v !== 1 || !Array.isArray(q.items) || typeof q.touched !== 'number' || now - q.touched > RECONNECT_TTL || now < q.touched - 60_000) return null
    const items = q.items.filter(i => i && PLATFORMS.includes(i.platform) && Number.isInteger(i.id) && i.id > 0)
      .map(i => ({ platform: i.platform, id: i.id, org_id: typeof i.org_id === 'number' ? i.org_id : null, name: typeof i.name === 'string' ? i.name : '' }))
    if (!items.length) return null
    const keys = new Set(items.map(itemKey))
    const results: Record<string, Outcome> = {}
    for (const [k, v] of Object.entries(q.results && typeof q.results === 'object' ? q.results : {})) if (keys.has(k) && (v === 'done' || v === 'skipped')) results[k] = v
    return {
      v: 1, items, results,
      pending: typeof q.pending === 'string' && keys.has(q.pending) ? q.pending : null,
      note: q.note === 'other' || q.note === 'failed' || q.note === 'unchanged' ? q.note : null,
      blocked: Array.isArray(q.blocked) ? q.blocked.filter(b => b && typeof b.name === 'string').map(b => ({ name: b.name, owner: typeof b.owner === 'string' ? b.owner : null })) : [],
      touched: q.touched,
    }
  } catch { return null }
}
