// Logique pure de la page Comptes (testée avec Node, sans React) ; la même règle vit dans l'app
// (mobile/src/features/accounts/logic.ts). Ordre : ce qui demande une action d'abord, puis par plateforme et
// par nom. Les outils de liste apparaissent selon le NOMBRE de comptes, pas selon la taille de l'écran :
// ≤ 5 : la liste seule ; ≥ 6 : pastilles de filtre ; ≥ 15 : recherche ; ≥ 50 : sections (par groupe, sinon par
// plateforme), repliables, affichées par tranches.
import type { Account, Group, GroupColor, Platform } from '../api'

type Acc = Pick<Account, 'platform' | 'id' | 'name' | 'needs_reconnect' | 'mode' | 'stats'>
  & { missing_scopes?: string[]; username?: string; handle?: string | null; groups?: number[]; status?: Account['status'] }

/** Déconnecté depuis Chapote : jetons supprimés, le compte reste listé jusqu'à « Supprimer les données ». */
export const isDisconnected = (a: { status?: Account['status'] }) => a.status === 'disconnected'

export const PLATFORM_ORDER: Platform[] = ['tiktok', 'youtube', 'instagram', 'threads', 'facebook']
export const accountKey = (a: { platform: Platform; id: number }) => `${a.platform}:${a.id}`
/** Connexion possible d'après /config. */
export function connectEnabled(config: { tiktok?: boolean; youtube?: boolean; instagram_api?: boolean; threads?: boolean; facebook?: boolean } | null | undefined, p: Platform): boolean {
  if (!config) return false
  return (p === 'instagram' ? config.instagram_api : config[p]) ?? false
}
/** Plateformes proposées à la connexion : Threads et Facebook seulement quand /config les ouvre (les autres sont
 *  toujours listées, grisées si le module est éteint). */
export function connectChoices(config: Parameters<typeof connectEnabled>[0]): Platform[] {
  return PLATFORM_ORDER.filter(p => (p === 'threads' || p === 'facebook' ? connectEnabled(config, p) : true))
}
/** Pastilles de filtre par plateforme (planning, vidéos) : TikTok, YouTube, Instagram toujours ; Threads et Facebook
 *  seulement avec un compte de cette plateforme. */
export function chipPlatforms(accounts: { platform: Platform }[]): Platform[] {
  return PLATFORM_ORDER.filter(p => (p !== 'threads' && p !== 'facebook') || accounts.some(a => a.platform === p))
}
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
  | { key: string; kind: 'group'; group: { id: number; name: string; color: GroupColor | null }; accounts: A[] }
  | { key: string; kind: 'platform'; platform: Platform; accounts: A[] }
  | { key: string; kind: 'none'; accounts: A[] }

/** Sections : par groupe (un groupe = un client ; un compte dans deux groupes apparaît dans les deux),
 *  puis « Sans groupe » ; sans aucun groupe utile : par plateforme. L'ordre de `list` est gardé. */
export function sectionsOf<A extends Acc>(list: A[], groups: Pick<Group, 'id' | 'name' | 'color' | 'accounts'>[]): Section<A>[] {
  const keys = new Set(list.map(accountKey))
  const inGroup = new Set<string>()
  const out: Section<A>[] = []
  const sorted = [...groups].sort((x, y) => fold(x.name).localeCompare(fold(y.name)) || x.id - y.id)
  for (const g of sorted) {
    const members = new Set(g.accounts.map(accountKey).filter(k => keys.has(k)))
    if (!members.size) continue
    members.forEach(k => inGroup.add(k))
    out.push({ key: `g${g.id}`, kind: 'group', group: { id: g.id, name: g.name, color: g.color }, accounts: list.filter(a => members.has(accountKey(a))) })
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

// ---- « Ajouter à un groupe » en lot. Un groupe vit chez UN propriétaire (l'espace de ses comptes) : les comptes
// d'un autre propriétaire n'y entrent pas (signalés, pas envoyés). Créer un groupe : chez un propriétaire dont je
// suis administrateur (mon espace perso compris).

type SpaceRole = { org_id: number | null; cm_role?: string }
const admins = (spaces: SpaceRole[], org: number | null) => (spaces.find(s => s.org_id === org)?.cm_role || 'admin') === 'admin'

/** Groupes où je peux ajouter des comptes : ceux dont je suis admin (créateur compris). */
export const groupChoices = <G extends { can_share?: boolean }>(groups: G[]): G[] => groups.filter(g => g.can_share)

/** Où créer le nouveau groupe : le propriétaire (que j'administre) qui a le plus de comptes choisis ;
 *  undefined si je n'administre aucun d'eux. */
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
