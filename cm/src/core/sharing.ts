// FICHIER COPIÉ depuis shared/cm-core/sharing.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles du partage (page Partage du site, écran Partage de l'app), sans interface ni traduction : les textes rendus
// sont des clés françaises, traduites par l'appelant (dictionnaire commun). Source unique : shared/cm-core/ (voir
// accounts.ts). Ni DOM ni React ici : le drapeau de retour d'une connexion (sessionStorage) reste au site
// (cm/src/components/groups-logic.ts), seule sa lecture (groupReturn) est ici.
//
// - Outils de liste selon le NOMBRE d'éléments (pas la taille d'écran) : listTools de accounts.ts (≤ 5 rien ; ≥ 6
//   pastilles de filtre ; ≥ 15 recherche ; ≥ 50 sections par groupe, avec « tout cocher » par section).
// - Partager = ajouter quelqu'un à un groupe (fusion du 01/12/2026) : « Donner accès » choisit des groupes, ou en
//   crée un avec mes comptes cochés. Un groupe appartient à une personne et ne contient que ses comptes ; photo,
//   titre et description par défaut : ceux du premier compte (règles communes : groups.ts).
// - Rôles : un niveau reçu sur un groupe ne vaut que pour les comptes de ce groupe.
import { accountKey } from './accounts.ts'
import type { ShareStatus } from './api-sharing.ts'
import { addableAccounts, myAccounts } from './groups.ts'
import { PLATFORM_IDS, type Platform } from './platforms.ts'
import { fold } from './text.ts'
import type { CmRole } from './types'

/** Niveau donné sur un groupe (le rôle de l'API). */
export type Role = CmRole

/** Les trois niveaux, du plus courant au plus large : [valeur, nom, ce que la personne peut faire]. */
export const ROLES: [Role, string, string][] = [
  ['editor', 'Peut publier', 'Programme, modifie et annule les publications de ces comptes, et répond aux commentaires.'],
  ['viewer', 'Lecture seule', 'Voit le planning, les publications et les statistiques de ces comptes, sans rien modifier.'],
  ['admin', 'Admin', 'Comme « Peut publier », et invite d’autres personnes sur ce groupe, règle leur niveau, y connecte de nouveaux comptes ou en retire.'],
]
export const ROLE_NAME: Record<Role, string> = { admin: 'Admin', editor: 'Peut publier', viewer: 'Lecture seule' }
/** Ce qui reste réservé, quel que soit le niveau donné (spec §1.7). */
export const RESERVED = [
  'Changer la photo, le titre ou la description du groupe, ou le supprimer : seulement la personne à qui il appartient.',
  'Déconnecter un compte ou en changer le propriétaire : seulement son propriétaire.',
]
export const STATUS_NAME: Record<ShareStatus, string> = { accepted: 'A accepté', pending: 'En attente', declined: 'A refusé' }

/** Ce que ces règles lisent d'un compte et d'un groupe (les types Account et Group de chaque projet conviennent). */
export interface AccountLike { platform: Platform; id: number; name?: string | null; username?: string | null; handle?: string | null; org_id?: number | null; mine?: boolean; groups?: number[] }
export interface GroupLike { id: number; name: string; color?: string | null; avatar_url?: string | null; org_id?: number | null; accounts: { platform: Platform; id: number }[]; can_share?: boolean; can_rename?: boolean; my_role?: Role }

/** Clé d'un compte coché (accountKey, « tiktok:12 ») → compte tel que l'API l'attend dans un groupe. */
export const fromKey = (k: string) => { const [platform, id] = k.split(':'); return { platform: platform as Platform, account_id: Number(id) } }
const norm = (s: string | null | undefined) => fold(s || '')

/** Comptes que je peux mettre dans un nouveau groupe (et donc partager) : les miens. */
export const shareableAccounts = <A extends AccountLike>(accounts: A[]): A[] => myAccounts(accounts)

/** Comptes ajoutables à un groupe existant : ceux de sa propriétaire (pour elle seule), qui n'y sont pas déjà. */
export const addableToGroup = <A extends AccountLike>(accounts: A[], g: GroupLike): A[] => addableAccounts(accounts, g)

/** Comptes affichés : plateforme, puis recherche sans accents ni @ de tête sur nom, pseudo, handle et plateforme. */
export function filterAccounts<A extends AccountLike>(accounts: A[], f: { platform?: Platform | null; q?: string }): A[] {
  const q = norm(f.q).trim()
  return accounts.filter(a => (!f.platform || a.platform === f.platform)
    && (!q || norm(`${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.platform}`).includes(q)))
}

/** Plateformes présentes (pastilles de filtre), dans l'ordre habituel. */
export const platformsOf = (accounts: AccountLike[]): Platform[] =>
  PLATFORM_IDS.filter(p => accounts.some(a => a.platform === p))

/** Sections par groupe (≥ 50 comptes) : chaque groupe avec ses comptes, puis « Sans groupe ».
 *  Un compte de plusieurs groupes apparaît dans chacun (cocher l'un coche l'autre : même clé). */
export function sectionsByGroup<A extends AccountLike, G extends GroupLike>(accounts: A[], groups: G[]): { key: string; group: G | null; items: A[] }[] {
  const out: { key: string; group: G | null; items: A[] }[] = []
  const seen = new Set<string>()
  for (const g of groups) {
    const keys = new Set(g.accounts.map(accountKey))
    const items = accounts.filter(a => keys.has(accountKey(a)))
    if (!items.length) continue
    items.forEach(a => seen.add(accountKey(a)))
    out.push({ key: `g${g.id}`, group: g, items })
  }
  const rest = accounts.filter(a => !seen.has(accountKey(a)))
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
  groups: PersonGroupLike[]; can_manage: boolean
}

/** Personnes visibles sur un groupe (hors refus), par groupe. */
export function peopleByGroup(people: PersonLike[]): Map<number, number> {
  const out = new Map<number, number>()
  for (const p of people) for (const g of p.groups) if (g.status !== 'declined') out.set(g.group_id, (out.get(g.group_id) || 0) + 1)
  return out
}

export const hasPending = (p: PersonLike) => p.status === 'pending' || p.groups.some(g => g.status === 'pending')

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
/** Paramètres de l'adresse : texte de recherche (« ?vue=… ») ou URLSearchParams déjà lus. */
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

// --------------------------------------------------------------------------
// Retour sur un groupe après la connexion d'un compte lancée depuis sa fiche
// --------------------------------------------------------------------------
// Le site garde « <id>:<horodatage> » pendant le passage chez la plateforme (markGroupConnect) et le relit au retour
// (takeGroupConnect) pour rouvrir ce groupe dans Partage au lieu de la page Comptes. 30 minutes au plus : une
// connexion abandonnée ne détourne pas la suivante.

export const GROUP_CONNECT_TTL = 30 * 60_000

/** Groupe à rouvrir d'après la valeur gardée (« <id>:<horodatage> ») ; null si absente, abîmée ou trop vieille. */
export function groupReturn(raw: string | null, now: number): number | null {
  const m = /^(\d{1,10}):(\d{1,15})$/.exec(raw || '')
  if (!m) return null
  const at = Number(m[2])
  return now - at >= 0 && now - at < GROUP_CONNECT_TTL ? Number(m[1]) : null
}
