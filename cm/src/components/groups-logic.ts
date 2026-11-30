// Règles de la page Partage, sans React ni traduction (testées par groups-logic.test.ts ; mêmes règles dans
// l'app : mobile/src/features/people/logic.ts). Les textes rendus sont des clés françaises, traduites par l'appelant.
//
// - Outils de liste selon le NOMBRE d'éléments (pas la taille d'écran) : ≤ 5 rien ; ≥ 6 pastilles de filtre ;
//   ≥ 15 recherche ; ≥ 50 regroupement en sections (par groupe) avec « tout cocher » par section.
// - Un accès (« Donner accès ») réunit des comptes d'un même propriétaire : l'API rattache le groupe à l'espace
//   du premier compte coché ; on ne propose donc que des comptes de ce même espace une fois le premier coché.
// - Rôles : un niveau reçu sur un groupe ne vaut que pour les comptes de ce groupe.

export type Role = 'admin' | 'editor' | 'viewer'
export type Platform = 'tiktok' | 'youtube' | 'instagram' | 'threads' | 'facebook'
export type ShareStatus = 'accepted' | 'pending' | 'declined'

export interface ListTools { chips: boolean; search: boolean; sections: boolean }
export const listTools = (n: number): ListTools => ({ chips: n >= 6, search: n >= 15, sections: n >= 50 })

/** Les trois niveaux, du plus courant au plus large : [valeur, nom, ce que la personne peut faire]. */
export const ROLES: [Role, string, string][] = [
  ['editor', 'Peut publier', 'Programme, modifie et annule les publications de ces comptes, et répond aux commentaires.'],
  ['viewer', 'Lecture seule', 'Voit le planning, les publications et les statistiques de ces comptes, sans rien modifier.'],
  ['admin', 'Admin', 'Comme « Peut publier », et invite d’autres personnes sur ce groupe, règle leur niveau, ajoute ses propres comptes au groupe ou en retire.'],
]
export const ROLE_NAME: Record<Role, string> = { admin: 'Admin', editor: 'Peut publier', viewer: 'Lecture seule' }
/** Ce qui reste réservé, quel que soit le niveau donné (spec §1.7). */
export const RESERVED = [
  'Renommer ou supprimer le groupe : seulement la personne qui l’a créé.',
  'Déconnecter un compte ou en changer le propriétaire : seulement son propriétaire.',
]
export const STATUS_NAME: Record<ShareStatus, string> = { accepted: 'A accepté', pending: 'En attente', declined: 'A refusé' }

export interface AccountLike { platform: Platform; id: number; name?: string | null; username?: string | null; handle?: string | null; org_id?: number | null; groups?: number[] }
export interface SpaceLike { org_id: number | null; cm_role?: Role }
export interface GroupLike { id: number; name: string; color?: string | null; org_id?: number | null; accounts: { platform: Platform; id: number }[]; can_share?: boolean; can_rename?: boolean; my_role?: Role }

export const accKey = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
export const fromKey = (k: string) => { const [platform, id] = k.split(':'); return { platform: platform as Platform, account_id: Number(id) } }
const norm = (s: string | null | undefined) => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/^@/, '')

/** Comptes que je peux mettre dans un nouvel accès : ceux des espaces que j'administre (mon espace perso compris). */
export function shareableAccounts<A extends AccountLike>(accounts: A[], spaces: SpaceLike[]): A[] {
  return accounts.filter(a => (spaces.find(s => s.org_id === (a.org_id ?? null))?.cm_role || 'admin') === 'admin')
}

/** Comptes ajoutables à un groupe existant : ceux de son espace (pour son créateur), qui n'y sont pas déjà. */
export function addableToGroup<A extends AccountLike>(accounts: A[], spaces: SpaceLike[], g: GroupLike): A[] {
  if (!g.can_rename) return []
  const inside = new Set(g.accounts.map(accKey))
  return shareableAccounts(accounts, spaces).filter(a => (a.org_id ?? null) === (g.org_id ?? null) && !inside.has(accKey(a)))
}

/** Un compte coché fixe l'espace : les comptes d'un autre propriétaire ne sont plus cochables. */
export function lockedSpace<A extends AccountLike>(accounts: A[], picked: string[]): number | null | undefined {
  const first = accounts.find(a => picked.includes(accKey(a)))
  return first ? first.org_id ?? null : undefined
}

export function filterAccounts<A extends AccountLike>(accounts: A[], f: { platform?: Platform | null; q?: string }): A[] {
  const q = norm(f.q).trim()
  return accounts.filter(a => (!f.platform || a.platform === f.platform)
    && (!q || norm(`${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.platform}`).includes(q)))
}

/** Plateformes présentes (pastilles de filtre), dans l'ordre habituel. */
export const platformsOf = (accounts: AccountLike[]): Platform[] =>
  (['tiktok', 'youtube', 'instagram', 'threads', 'facebook'] as Platform[]).filter(p => accounts.some(a => a.platform === p))

/** Sections par groupe (≥ 50 comptes) : chaque groupe avec ses comptes, puis « Sans groupe ».
 *  Un compte de plusieurs groupes apparaît dans chacun (cocher l'un coche l'autre : même clé). */
export function sectionsByGroup<A extends AccountLike>(accounts: A[], groups: GroupLike[]): { key: string; group: GroupLike | null; items: A[] }[] {
  const out: { key: string; group: GroupLike | null; items: A[] }[] = []
  const seen = new Set<string>()
  for (const g of groups) {
    const keys = new Set(g.accounts.map(accKey))
    const items = accounts.filter(a => keys.has(accKey(a)))
    if (!items.length) continue
    items.forEach(a => seen.add(accKey(a)))
    out.push({ key: `g${g.id}`, group: g, items })
  }
  const rest = accounts.filter(a => !seen.has(accKey(a)))
  if (rest.length) out.push({ key: 'none', group: null, items: rest })
  return out
}

/** Cocher / décocher toute une liste d'un coup (section, résultats filtrés). */
export function toggleAll(picked: string[], keys: string[]): string[] {
  const all = keys.length > 0 && keys.every(k => picked.includes(k))
  return all ? picked.filter(k => !keys.includes(k)) : [...picked, ...keys.filter(k => !picked.includes(k))]
}

// --------------------------------------------------------------------------
// Personnes
// --------------------------------------------------------------------------

export interface PersonGroupLike { share_id: number; group_id: number; role: Role; status: ShareStatus; accounts: number }
export interface PersonLike {
  email: string; name: string | null; status: ShareStatus; role: Role; accounts: number
  groups: PersonGroupLike[]; other_access: { role: Role; all: boolean; accounts: number; pending: boolean; owner: boolean }[]; can_manage: boolean
}

/** Personnes visibles sur un groupe (hors refus), par groupe. */
export function peopleByGroup(people: PersonLike[]): Map<number, number> {
  const out = new Map<number, number>()
  for (const p of people) for (const g of p.groups) if (g.status !== 'declined') out.set(g.group_id, (out.get(g.group_id) || 0) + 1)
  return out
}

export const hasPending = (p: PersonLike) => p.status === 'pending' || p.groups.some(g => g.status === 'pending') || p.other_access.some(o => o.pending)

export function filterPeople<P extends PersonLike>(people: P[], f: { pending?: boolean; q?: string }): P[] {
  const q = norm(f.q).trim()
  return people.filter(p => (!f.pending || hasPending(p)) && (!q || norm(`${p.name || ''} ${p.email}`).includes(q)))
}

// --------------------------------------------------------------------------
// Adresse de la page : /partage?vue=&groupe=&personne=&invitation=&lien=
// --------------------------------------------------------------------------

export type View = 'personnes' | 'groupes' | 'avec-moi'
export const VIEWS: View[] = ['personnes', 'groupes', 'avec-moi']

export interface PageParams { view: View | null; group: number | null; person: string | null; invitation: number | null; link: string | null }
export function readParams(search: string | URLSearchParams): PageParams {
  const p = typeof search === 'string' ? new URLSearchParams(search) : search
  const num = (k: string) => { const v = Number(p.get(k)); return Number.isInteger(v) && v > 0 ? v : null }
  const v = p.get('vue') as View | null
  return {
    view: v && VIEWS.includes(v) ? v : null,
    group: num('groupe'), person: (p.get('personne') || '').trim().toLowerCase() || null,
    invitation: num('invitation'), link: (p.get('lien') || '').trim() || null,
  }
}

/** Vues à montrer (une vue vide n'a pas d'onglet) et vue ouverte : celle demandée si elle existe, sinon la première.
 *  « Mes groupes » existe dès que j'en gère un, ou que je peux en créer (comptes à moi) et que la page a déjà
 *  autre chose (personnes, partagé avec moi). Tout vide : l'état vide propose « Donner accès » et « Nouveau groupe ». */
export function views(n: { people: number; groups: number; withMe: number; canCreate: boolean }, asked: View | null): { tabs: View[]; open: View | null } {
  const tabs = VIEWS.filter(v => v === 'personnes' ? n.people > 0
    : v === 'groupes' ? n.groups > 0 || (n.canCreate && (n.people > 0 || n.withMe > 0)) : n.withMe > 0)
  return { tabs, open: asked && tabs.includes(asked) ? asked : tabs[0] ?? null }
}

// Connexion d'un compte directement dans un groupe (fiche du groupe → TikTok, Google, Instagram, Threads ou Facebook) : au retour
// (pages/Callback.tsx), on revient sur ce groupe dans Partage au lieu de la page Comptes. Drapeau de session de
// 30 minutes au plus (une connexion abandonnée ne détourne pas la suivante).
const GROUP_CONNECT = 'cm.partage.connect'
export const GROUP_CONNECT_TTL = 30 * 60_000

/** Groupe à rouvrir d'après la valeur gardée (« <id>:<horodatage> ») ; null si absente, abîmée ou trop vieille. */
export function groupReturn(raw: string | null, now: number): number | null {
  const m = /^(\d{1,10}):(\d{1,15})$/.exec(raw || '')
  if (!m) return null
  const at = Number(m[2])
  return now - at >= 0 && now - at < GROUP_CONNECT_TTL ? Number(m[1]) : null
}
export function markGroupConnect(groupId: number, now = Date.now()): void {
  try { sessionStorage.setItem(GROUP_CONNECT, `${groupId}:${now}`) } catch { /* stockage indisponible */ }
}
/** Lu une seule fois (effacé), au retour de la connexion. */
export function takeGroupConnect(now = Date.now()): number | null {
  try { const v = sessionStorage.getItem(GROUP_CONNECT); sessionStorage.removeItem(GROUP_CONNECT); return groupReturn(v, now) }
  catch { return null }
}
