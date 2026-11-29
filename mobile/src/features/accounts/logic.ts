// Logique pure des comptes, groupes et du partage (testée avec Node, sans React Native).
// Liste des comptes : même règle que le site (cm/src/pages/accounts-logic.ts) : ce qui demande une action
// d'abord, puis par plateforme et par nom ; outils selon le NOMBRE de comptes : ≥ 6 pastilles de filtre,
// ≥ 15 recherche, ≥ 50 sections (par groupe, sinon par plateforme), repliables, affichées par tranches.
import type { Account, CmRole, Config, Group, GroupColor, Person, Platform } from '../../lib/api'

export const akey = (p: Platform, id: number) => `${p}:${id}`
export function parseKey(k: string): { platform: Platform; account_id: number } {
  const [platform, id] = k.split(':')
  return { platform: platform as Platform, account_id: Number(id) }
}
/** Clé de la fiche compte (« tiktok:12 ») ; null si elle est mal formée. */
export function parseAccountKey(k: string | null | undefined): { platform: Platform; id: number } | null {
  const m = /^(tiktok|youtube|instagram):(\d{1,10})$/.exec(k || '')
  return m ? { platform: m[1] as Platform, id: Number(m[2]) } : null
}

export const CONNECT_HINT: Record<Platform, string> = {
  tiktok: 'Pour connecter un autre compte, connectez-vous d’abord à ce compte sur tiktok.com dans le navigateur du téléphone.',
  youtube: 'Pour une chaîne de marque, choisissez-la sur l’écran Google qui s’ouvre.',
  instagram: 'Compte professionnel (Créateur ou Entreprise) seulement.',
}
export const BROWSER_HINT = 'Si cm.chapote.fr vous demande de vous connecter, connectez-vous puis relancez la connexion.'

export function connectEnabled(config: Pick<Config, 'tiktok' | 'youtube' | 'instagram_api'> | null, p: Platform): boolean {
  return (p === 'tiktok' ? config?.tiktok : p === 'youtube' ? config?.youtube : config?.instagram_api) ?? false
}

export const groupsOf = <G extends Group>(groups: G[], a: Pick<Account, 'platform' | 'id'>) =>
  groups.filter(g => g.accounts.some(x => x.platform === a.platform && x.id === a.id))

export const toggleIn = <T>(list: T[], v: T): T[] => (list.includes(v) ? list.filter(x => x !== v) : [...list, v])

const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
/** Filtre d'une liste déjà chargée (choix des comptes d'un groupe ou d'un accès). */
export function filterAccounts<A extends Pick<Account, 'name' | 'platform'> & { username?: string; handle?: string | null }>(list: A[], q: string): A[] {
  const t = fold(q.trim())
  if (!t) return list
  return list.filter(a => fold(`${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.platform}`).includes(t))
}

export type GroupBody = { name: string; color: GroupColor; accounts: { platform: Platform; account_id: number }[] }
export const groupBody = (name: string, color: GroupColor, picked: string[]): GroupBody =>
  ({ name: name.trim(), color, accounts: picked.map(parseKey) })

/** Jeton de reprise quand le compte est déjà relié ailleurs (erreur `account_taken`). */
export function claimToken(e: unknown): string | null {
  const d = (e as { data?: Record<string, unknown> } | null)?.data
  return d && d.code === 'account_taken' && typeof d.claim_token === 'string' ? d.claim_token : null
}

// ---------- Liste des comptes ----------

type Acc = Pick<Account, 'platform' | 'id' | 'name' | 'needs_reconnect' | 'mode' | 'stats'>
  & { missing_scopes?: string[]; username?: string; handle?: string | null }

export const PLATFORM_ORDER: Platform[] = ['tiktok', 'youtube', 'instagram']

/** Ce qui demande une action : connexion expirée (publications en pause), ou nouvelles permissions à donner. */
export type Problem = 'reconnect' | 'permissions'
export function problemOf(a: Acc): Problem | null {
  if (a.needs_reconnect) return 'reconnect'
  if ((a.missing_scopes?.length ?? 0) > 0) return 'permissions'
  return null
}

export type Tone = 'ok' | 'warn' | 'danger' | 'muted'
/** État affiché sur la ligne d'un compte. */
export function stateOf(a: Acc): { label: string; tone: Tone } {
  if (a.needs_reconnect) return { label: 'À reconnecter', tone: 'danger' }
  if ((a.missing_scopes?.length ?? 0) > 0) return { label: 'Permissions à donner', tone: 'warn' }
  if (a.mode === 'routine') return { label: 'Routine', tone: 'muted' }
  if (a.stats?.error) return { label: 'Relevé en échec', tone: 'warn' }
  return { label: 'Connecté', tone: 'ok' }
}

const rank = (a: Acc) => (a.needs_reconnect ? 0 : (a.missing_scopes?.length ?? 0) > 0 ? 1 : a.stats?.error ? 2 : 3)
const nameOf = (a: Acc) => fold(a.name || a.username || a.handle || '').replace(/^@/, '')

/** À traiter d'abord, puis TikTok · YouTube · Instagram, puis par nom (sans accents ni @). */
export function sortAccounts<A extends Acc>(list: A[]): A[] {
  return [...list].sort((x, y) => rank(x) - rank(y)
    || PLATFORM_ORDER.indexOf(x.platform) - PLATFORM_ORDER.indexOf(y.platform)
    || nameOf(x).localeCompare(nameOf(y)) || x.id - y.id)
}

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
  const needle = fold(q.trim()).replace(/^@/, '')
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

/** Sections : par groupe (un compte dans deux groupes apparaît dans les deux), puis « Sans groupe » ;
 *  sans aucun groupe utile : par plateforme. L'ordre de `list` est gardé. */
export function sectionsOf<A extends Acc>(list: A[], groups: Pick<Group, 'id' | 'name' | 'color' | 'accounts'>[]): Section<A>[] {
  const keys = new Set(list.map(a => akey(a.platform, a.id)))
  const inGroup = new Set<string>()
  const out: Section<A>[] = []
  const sorted = [...groups].sort((x, y) => fold(x.name).localeCompare(fold(y.name)) || x.id - y.id)
  for (const g of sorted) {
    const members = new Set(g.accounts.map(x => akey(x.platform, x.id)).filter(k => keys.has(k)))
    if (!members.size) continue
    members.forEach(k => inGroup.add(k))
    out.push({ key: `g${g.id}`, kind: 'group', group: { id: g.id, name: g.name, color: g.color }, accounts: list.filter(a => members.has(akey(a.platform, a.id))) })
  }
  if (!out.length) {
    return PLATFORM_ORDER.map(p => ({ key: p, kind: 'platform' as const, platform: p, accounts: list.filter(a => a.platform === p) }))
      .filter(s => s.accounts.length)
  }
  const rest = list.filter(a => !inGroup.has(akey(a.platform, a.id)))
  if (rest.length) out.push({ key: 'none', kind: 'none', accounts: rest })
  return out
}

export const SECTION_PAGE = 50
export function initiallyOpen<A extends Acc>(sections: Section<A>[]): Set<string> {
  if (sections.length <= 3) return new Set(sections.map(s => s.key))
  return new Set(sections.filter(s => s.accounts.some(a => problemOf(a))).map(s => s.key))
}

// ---------- Personnes et partage ----------

export const ROLE_CHOICES: [CmRole, string, string][] = [
  ['editor', 'Peut publier', 'Programme, modifie et annule les publications.'],
  ['viewer', 'Lecture seule', 'Voit le planning et les statistiques.'],
  ['admin', 'Admin', 'Tout l’espace : comptes, groupes, personnes.'],
]
export const ROLE_NAME: Record<CmRole, string> = { admin: 'Admin', editor: 'Peut publier', viewer: 'Lecture seule' }
export type PeopleSort = 'added' | 'name' | 'role'
export const PEOPLE_SORTS: [PeopleSort, string][] = [['added', 'Ajout'], ['name', 'Nom'], ['role', 'Accès']]

export function scopeText(p: Pick<Person, 'role' | 'scope'>, groupName: (id: number) => string | undefined, accountName: (k: string) => string | undefined): string {
  if (p.role === 'admin' || p.scope.all) return 'Tous les comptes'
  const parts = [...p.scope.groups.map(groupName), ...p.scope.accounts.map(accountName)].filter(Boolean)
  return parts.length ? parts.join(', ') : 'Aucun compte'
}
export function personLine(p: Pick<Person, 'pending' | 'owner' | 'role' | 'scope'>, scope: string): string {
  return `${p.pending ? 'Invitation envoyée · ' : ''}${p.owner ? 'Propriétaire · ' : ''}${scope}`
}
export function shareDoneText(r: { invited?: boolean; message?: string }, email: string, label: string): string {
  if (r.message) return r.message
  return r.invited ? `Invitation envoyée à ${email} : l’accès s’ouvrira à son inscription.` : `${email} a maintenant accès à ${label}.`
}
export const roleHint = (role: CmRole, desc: string, label: string) => (role === 'admin' ? desc : `${desc} Seulement ${label}.`)
export const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim())
