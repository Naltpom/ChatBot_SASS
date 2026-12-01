// FICHIER COPIÉ depuis shared/cm-core/accounts.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles communes des comptes (liste, états, tri, filtres, sections, sélection en lot, groupes) : UNE seule source
// pour le site (cm/) et l'app (mobile/). Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce
// fichier dans cm/src/core/ et mobile/src/core/ (la CI refuse une copie modifiée à la main ou pas à jour).
// Ordre : ce qui demande une action d'abord, puis par plateforme et par nom. Les outils de liste apparaissent selon
// le NOMBRE de comptes : ≤ 5 la liste seule ; ≥ 6 pastilles de filtre ; ≥ 15 recherche ; ≥ 50 sections.
import type { AccountStatus, GroupColor, Platform } from './types'

/** Ce que ces règles lisent d'un compte (le type Account de chaque projet convient). */
export interface AccountLike {
  platform: Platform; id: number; name: string | null; needs_reconnect: boolean; mode?: string
  stats?: { error?: string | null } | null
  missing_scopes?: string[]; username?: string | null; handle?: string | null; groups?: number[]; status?: AccountStatus
}
type Acc = AccountLike
/** Groupe (le type Group de chaque projet convient). */
export interface GroupLike { id: number; name: string; color: GroupColor | null; avatar_url?: string | null; accounts: { platform: Platform; id: number }[] }

export const PLATFORM_ORDER: Platform[] = ['tiktok', 'youtube', 'instagram', 'threads', 'facebook']
export const accountKey = (a: { platform: Platform; id: number }) => `${a.platform}:${a.id}`

/** Déconnecté depuis Chapote : jetons supprimés, le compte reste listé jusqu'à « Supprimer les données ». */
export const isDisconnected = (a: { status?: AccountStatus }) => a.status === 'disconnected'

/** « tiktok:12 » → { platform, id } (null si l'adresse est mal formée). */
export function parseAccountKey(k: string | null | undefined): { platform: Platform; id: number } | null {
  const m = /^(tiktok|youtube|instagram|threads|facebook):(\d{1,10})$/.exec(k || '')
  return m ? { platform: m[1] as Platform, id: Number(m[2]) } : null
}

/** Ce qui demande une action : connexion expirée (publications en pause), ou nouvelles permissions à donner. */
export type Problem = 'reconnect' | 'permissions'
export function problemOf(a: Acc): Problem | null {
  if (isDisconnected(a)) return null           // choix de la personne : rien « à traiter »
  if (a.needs_reconnect) return 'reconnect'
  if ((a.missing_scopes?.length ?? 0) > 0) return 'permissions'
  return null
}

export type Tone = 'ok' | 'warn' | 'danger' | 'muted'
/** État affiché sur la ligne d'un compte. */
export function stateOf(a: Acc): { label: string; tone: Tone } {
  if (isDisconnected(a)) return { label: 'Déconnecté', tone: 'muted' }
  if (a.needs_reconnect) return { label: 'Expiré · à reconnecter', tone: 'danger' }
  if ((a.missing_scopes?.length ?? 0) > 0) return { label: 'Droits à mettre à jour', tone: 'warn' }
  if (a.mode === 'routine') return { label: 'Routine', tone: 'muted' }
  if (a.stats?.error) return { label: 'Relevé en échec', tone: 'warn' }
  return { label: 'Connecté', tone: 'ok' }
}

const rank = (a: Acc) => (isDisconnected(a) ? 4 : a.needs_reconnect ? 0 : (a.missing_scopes?.length ?? 0) > 0 ? 1 : a.stats?.error ? 2 : 3)
const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/^@/, '')
const nameOf = (a: Acc) => fold(a.name || a.username || a.handle || '')

/** À traiter d'abord, puis TikTok · YouTube · Instagram · Threads · Facebook, puis par nom (sans accents ni @). */
export function sortAccounts<A extends Acc>(list: A[]): A[] {
  return [...list].sort((x, y) => rank(x) - rank(y)
    || PLATFORM_ORDER.indexOf(x.platform) - PLATFORM_ORDER.indexOf(y.platform)
    || nameOf(x).localeCompare(nameOf(y)) || x.id - y.id)
}

/** Outils de liste selon le nombre de comptes. */
export function listTools(n: number): { chips: boolean; search: boolean; sections: boolean } {
  return { chips: n >= 6, search: n >= 15, sections: n >= 50 }
}

export type Filter = 'all' | 'todo' | Platform
export interface FilterChip { value: Filter; count: number; alert: boolean }
/** Pastilles : Tous · À traiter (s'il y en a) · une par plateforme présente (s'il y en a au moins deux). */
export function filterChips(list: Acc[]): FilterChip[] {
  const todo = list.filter(a => problemOf(a)).length
  const chips: FilterChip[] = [{ value: 'all', count: list.length, alert: false }]
  if (todo) chips.push({ value: 'todo', count: todo, alert: true })
  const present = PLATFORM_ORDER.filter(p => list.some(a => a.platform === p))
  if (present.length > 1) {
    for (const p of present) {
      const mine = list.filter(a => a.platform === p)
      chips.push({ value: p, count: mine.length, alert: mine.some(a => problemOf(a) !== null) })
    }
  }
  return chips
}

export function matches(a: Acc, q: string): boolean {
  const needle = fold(q.trim())
  if (!needle) return true
  return fold(`${a.name || ''} ${a.username || ''} ${a.handle || ''}`).includes(needle)
}

export function applyFilter<A extends Acc>(list: A[], filter: Filter, q: string): A[] {
  return list.filter(a => (filter === 'all' || (filter === 'todo' ? problemOf(a) !== null : a.platform === filter)) && matches(a, q))
}

export type Section<A> =
  | { key: string; kind: 'group'; group: { id: number; name: string; color: GroupColor | null; avatar_url?: string | null; accounts: { platform: Platform; id: number }[] }; accounts: A[] }
  | { key: string; kind: 'platform'; platform: Platform; accounts: A[] }
  | { key: string; kind: 'none'; accounts: A[] }

/** Sections : par groupe (un groupe = un client ; un compte dans deux groupes apparaît dans les deux),
 *  puis « Sans groupe » ; sans aucun groupe utile : par plateforme. L'ordre de `list` est gardé. */
export function sectionsOf<A extends Acc>(list: A[], groups: GroupLike[]): Section<A>[] {
  const keys = new Set(list.map(accountKey))
  const inGroup = new Set<string>()
  const out: Section<A>[] = []
  const sorted = [...groups].sort((x, y) => fold(x.name).localeCompare(fold(y.name)) || x.id - y.id)
  for (const g of sorted) {
    const members = new Set(g.accounts.map(accountKey).filter(k => keys.has(k)))
    if (!members.size) continue
    members.forEach(k => inGroup.add(k))
    out.push({ key: `g${g.id}`, kind: 'group', group: { id: g.id, name: g.name, color: g.color, avatar_url: g.avatar_url ?? null, accounts: g.accounts }, accounts: list.filter(a => members.has(accountKey(a))) })
  }
  if (!out.length) {
    return PLATFORM_ORDER.map(p => ({ key: p, kind: 'platform' as const, platform: p, accounts: list.filter(a => a.platform === p) }))
      .filter(s => s.accounts.length)
  }
  const rest = list.filter(a => !inGroup.has(accountKey(a)))
  if (rest.length) out.push({ key: 'none', kind: 'none', accounts: rest })
  return out
}

/** Rendu progressif : nombre de lignes montrées d'une section avant « Afficher plus ». */
export const SECTION_PAGE = 50

/** Sections ouvertes au départ : toutes s'il y en a peu, sinon celles qui contiennent un compte à traiter. */
export function initiallyOpen<A extends Acc>(sections: Section<A>[]): Set<string> {
  if (sections.length <= 3) return new Set(sections.map(s => s.key))
  return new Set(sections.filter(s => s.accounts.some(a => problemOf(a))).map(s => s.key))
}

/** Profil du compte chez la plateforme (lien « Voir sur … ») ; null sans identifiant public connu. */
export function profileUrl(a: { platform: string; username?: string | null; handle?: string | null; page_id?: string | null }): string | null {
  if (a.platform === 'tiktok' && a.username) return `https://www.tiktok.com/@${encodeURIComponent(a.username)}`
  if (a.platform === 'instagram' && a.username) return `https://www.instagram.com/${encodeURIComponent(a.username)}/`
  if (a.platform === 'threads' && a.username) return `https://www.threads.com/@${encodeURIComponent(a.username)}`
  if (a.platform === 'facebook' && (a.username || a.page_id)) return `https://www.facebook.com/${encodeURIComponent((a.username || a.page_id)!)}`
  if (a.platform === 'youtube' && a.handle) return `https://www.youtube.com/${a.handle.startsWith('@') ? encodeURI(a.handle) : '@' + encodeURIComponent(a.handle)}`
  return null
}

// ---- Sélection en lot (≥ 50 comptes, spec §1.1) : cases par compte et « Tout le groupe » par section.

/** Coche ou décoche un compte. */
export function toggleKey(sel: ReadonlySet<string>, k: string): Set<string> {
  const n = new Set(sel); if (n.has(k)) n.delete(k); else n.add(k); return n
}

/** « Tout le groupe » : tout coché → tout décoché, sinon tout coché (comptes pas encore affichés compris). */
export function toggleSection(sel: ReadonlySet<string>, keys: string[]): Set<string> {
  const n = new Set(sel)
  if (keys.length && keys.every(k => n.has(k))) keys.forEach(k => n.delete(k)); else keys.forEach(k => n.add(k))
  return n
}

export function sectionState(sel: ReadonlySet<string>, keys: string[]): 'all' | 'some' | 'none' {
  const on = keys.filter(k => sel.has(k)).length
  return on === 0 ? 'none' : on === keys.length ? 'all' : 'some'
}

/** Ce que chaque action en lot peut viser dans la sélection : actualiser (pas en lecture seule, ni à reconnecter,
 *  ni géré par la routine), notifications (réglage de la personne : tous), donner accès (mes comptes). */
export function bulkTargets<A extends { platform: Platform; id: number; role?: string; mode?: string; needs_reconnect?: boolean; mine?: boolean; missing_scopes?: string[] }>(
  sel: ReadonlySet<string>, accounts: A[],
): { refresh: A[]; notify: A[]; share: A[]; group: A[]; reconnect: A[] } {
  const picked = accounts.filter(a => sel.has(accountKey(a)))
  return {
    refresh: picked.filter(a => a.mode !== 'routine' && !a.needs_reconnect && a.role !== 'viewer'),
    notify: picked,
    share: picked.filter(a => a.mine !== false),
    // Ajouter à un groupe : tous ; le serveur dit, compte par compte, ce qui n'a pas pu entrer (jamais ignoré en silence).
    group: picked,
    reconnect: picked.filter(a => a.needs_reconnect || (a.missing_scopes?.length ?? 0) > 0),
  }
}

// ---- « Ajouter à un groupe » en lot. Un groupe appartient à UNE personne et ne contient que ses comptes (même
// tiroir `org_id` : null = le mien, -N = celui de la personne N) : les comptes d'un autre propriétaire n'y entrent
// pas (signalés, pas envoyés). Créer un groupe : dans un tiroir que j'administre, c'est-à-dire le mien (un tiroir
// partagé avec moi est plafonné à « Peut publier » par le serveur).

type SpaceRole = { org_id: number | null; cm_role?: string }
const admins = (spaces: SpaceRole[], org: number | null) => (spaces.find(s => s.org_id === org)?.cm_role || 'admin') === 'admin'

/** Groupes où je peux ajouter des comptes : ceux dont je suis admin (créateur compris). */
export const groupChoices = <G extends { can_share?: boolean }>(groups: G[]): G[] => groups.filter(g => g.can_share)

/** Où créer le nouveau groupe : le tiroir (que j'administre) qui a le plus de comptes choisis ; undefined si je
 *  n'administre aucun d'eux. Les identifiants négatifs sont des tiroirs comme les autres. */
export function newGroupOrg(picked: { org_id?: number | null }[], spaces: SpaceRole[]): number | null | undefined {
  const count = new Map<number | null, number>()
  for (const a of picked) {
    const org = a.org_id ?? null
    if (admins(spaces, org)) count.set(org, (count.get(org) || 0) + 1)
  }
  let best: number | null | undefined, n = 0
  for (const [org, c] of count) if (c > n) { best = org; n = c }
  return best
}

/** Comptes à envoyer pour un groupe de ce propriétaire, et ceux d'un autre propriétaire (signalés). */
export function splitForGroup<A extends { org_id?: number | null }>(picked: A[], groupOrg: number | null | undefined): { send: A[]; otherOwner: A[] } {
  const org = groupOrg ?? null
  return { send: picked.filter(a => (a.org_id ?? null) === org), otherOwner: picked.filter(a => (a.org_id ?? null) !== org) }
}

/** Bilan d'un ajout : réponse du serveur + comptes d'un autre propriétaire écartés avant l'envoi. */
export function groupAddReport(counts: Partial<Record<'added' | 'already' | 'not_yours' | 'not_found' | 'full', number>>, otherOwner: number) {
  const c = (k: keyof typeof counts) => counts[k] || 0
  return { added: c('added'), already: c('already'), notYours: c('not_yours'), elsewhere: c('not_found') + otherOwner, full: c('full'),
    complete: c('not_yours') + c('not_found') + c('full') + otherOwner === 0 }
}

/** Un tiroir de comptes proposé au choix (mots-clés Instagram…) : `org` à envoyer à l'API, `mine` (à moi, quel que
 *  soit son identifiant : pendant la transition, mon équipe a encore un identifiant > 0), `owner` (nom de l'autre
 *  personne, sinon null). */
export interface DrawerChoice { org: number | null; mine: boolean; owner: string | null }

/** Tiroirs des comptes donnés, un par propriétaire, les miens d'abord (puis dans l'ordre des comptes). « À moi » se lit
 *  sur le compte (`mine`), jamais sur l'identifiant : un compte de mon équipe (id > 0) est à moi. */
export function drawerChoices(accounts: readonly { org_id?: number | null; mine?: boolean; owner?: string | null }[]): DrawerChoice[] {
  const byOrg = new Map<number | null, DrawerChoice>()
  for (const a of accounts) {
    const org = a.org_id ?? null
    if (!byOrg.has(org)) byOrg.set(org, { org, mine: a.mine !== false, owner: a.mine === false ? a.owner || null : null })
  }
  return [...byOrg.values()].sort((x, y) => Number(!x.mine) - Number(!y.mine))
}
