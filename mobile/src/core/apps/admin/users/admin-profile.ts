// FICHIER COPIÉ depuis shared/cm-core/apps/admin/users/admin-profile.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Administration → fiche d'une personne : onglets, chiffres des résumés et grille des règles personnelles, communs au
// site et à l'app. Données de GET /api/cm/admin/users/{id} (apps) et de GET …/platforms (réseaux). Sans interface.
import { isNetworkFeatureKey, networkQuotaKey, sortAdminNetworks, type AdminNetwork } from '../../../socle/network-admin.ts'

export const PROFILE_TABS = ['apps', 'reseaux', 'quotas', 'stockage'] as const
export type ProfileTab = typeof PROFILE_TABS[number]

/** Onglet lu dans l'adresse ; valeur absente ou inconnue : Apps. */
export const parseProfileTab = (v: string | null | undefined): ProfileTab =>
  (PROFILE_TABS as readonly string[]).includes(v ?? '') ? v as ProfileTab : 'apps'

/** Fonctionnalité d'une app telle que le profil la donne : `override` null = pas d'exception pour la personne. */
export interface ProfileFeatureLike { key: string; on: boolean; override: boolean | null }
/** Une app du profil : `access` null quand l'app ne se règle pas (elle est alors ouverte). */
export interface ProfileAppLike<F extends ProfileFeatureLike = ProfileFeatureLike> { access: F | null; features: readonly F[] }

export interface OpenCount { open: number; total: number }

export function appsOpenCount(apps: readonly Pick<ProfileAppLike, 'access'>[]): OpenCount {
  return { open: apps.filter(a => a.access == null || a.access.on).length, total: apps.length }
}

/** Exceptions montrées par l'onglet Apps : accès des apps et fonctionnalités, sauf celles que règle l'onglet Réseaux.
 *  Celles d'une app refusée comptent aussi : elles s'appliquent dès que l'app est rouverte. */
export function appsExceptionCount(apps: readonly ProfileAppLike[]): number {
  let n = 0
  for (const a of apps) {
    if (a.access?.override != null) n++
    for (const f of a.features) if (f.override != null && !isNetworkFeatureKey(f.key)) n++
  }
  return n
}

/** Natures réglables (`kind_*`) pour la personne, tous réseaux : une ligne par clé, dans l'ordre reçu. */
export function kindFeatures<F extends Pick<ProfileFeatureLike, 'key'>>(apps: readonly { features: readonly F[] }[]): F[] {
  const seen = new Set<string>()
  const out: F[] = []
  for (const a of apps) for (const f of a.features) {
    if (!f.key.startsWith('kind_') || seen.has(f.key)) continue
    seen.add(f.key)
    out.push(f)
  }
  return out
}

export function networksOpenCount(networks: readonly Pick<AdminNetwork, 'access'>[]): OpenCount {
  return { open: networks.filter(n => n.access.effective).length, total: networks.length }
}

type GridNetwork = Pick<AdminNetwork, 'platform' | 'access' | 'quotas'>
export interface NetworkQuotaGrid<N extends GridNetwork> {
  columns: string[]
  rows: { network: N; cells: (N['quotas'][number] | null)[] }[]
}

/** Grille réseau × nature des règles personnelles : réseaux ouverts seulement, dans l'ordre affiché ; colonnes dans
 *  l'ordre où les natures apparaissent sur ces réseaux. Le serveur donne un quota par nature acceptée : case null =
 *  nature que le réseau n'accepte pas. */
export function networkQuotaGrid<N extends GridNetwork>(networks: readonly N[]): NetworkQuotaGrid<N> {
  const open = sortAdminNetworks(networks).filter(n => n.access.effective)
  const columns: string[] = []
  for (const n of open) for (const q of n.quotas) if (!columns.includes(q.kind)) columns.push(q.kind)
  return {
    columns,
    rows: open.map(network => ({ network, cells: columns.map(kind => network.quotas.find(q => q.kind === kind) ?? null) })),
  }
}

/** Règle personnelle du profil (`quota_rules` de GET /api/cm/admin/users/{id}) : `*` vise toutes les plateformes ou
 *  toutes les natures. */
export interface QuotaRuleLike { platform: string; kind: string; max_posts: number | null }

/** Règles personnelles de la personne, communes (`*`) et réseaux fermés compris. Compté sur les règles et non sur
 *  `quotas[].scope` des réseaux : `scope` dit quelle règle donne la limite effective, donc une règle personnelle plus
 *  large que la globale n'y apparaît pas et une règle `*` y apparaît sur plusieurs cases. */
export function personalRuleCount(rules: readonly Pick<QuotaRuleLike, 'max_posts'>[]): number {
  return rules.filter(r => r.max_posts != null).length
}

/** Valeurs de départ de la grille, clés de `networkQuotaKey` : les règles personnelles exactes seulement (une règle
 *  `*` ne correspond à aucune case). */
export function quotaRuleDraft(rules: readonly QuotaRuleLike[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const r of rules) {
    if (r.platform !== '*' && r.kind !== '*' && r.max_posts != null) out[networkQuotaKey(r.platform, r.kind)] = String(r.max_posts)
  }
  return out
}

/** Valeur d'une case de la grille : vide → null (pas de règle personnelle), entier positif ou nul, sinon undefined
 *  (invalide). Même règle que l'envoi (`gridQuotaChanges`). */
export function parseQuotaCell(v: string | undefined): number | null | undefined {
  const s = (v ?? '').trim()
  if (!s) return null
  return /^\d+$/.test(s) ? Number(s) : undefined
}

type GridShape = { rows: readonly { network: Pick<AdminNetwork, 'platform'>; cells: readonly ({ kind: string } | null)[] }[] }

/** Règles envoyées par la grille : seulement ses cases (réseau ouvert × nature acceptée), changées ; vide → null,
 *  qui efface la règle personnelle. Une case d'un réseau fermé après la saisie ne part pas. Une case invalide : null
 *  en retour, rien ne part. */
export function gridQuotaChanges(before: Record<string, string>, draft: Record<string, string>, grid: GridShape):
  QuotaRuleLike[] | null {
  const out: QuotaRuleLike[] = []
  for (const { network, cells } of grid.rows) for (const cell of cells) {
    if (!cell) continue
    const key = networkQuotaKey(network.platform, cell.kind)
    const next = parseQuotaCell(draft[key])
    if (next === undefined) return null
    if (next !== parseQuotaCell(before[key])) out.push({ platform: network.platform, kind: cell.kind, max_posts: next })
  }
  return out
}

/** Stockage pour le résumé : pourcentage occupé, `'unlimited'` (sans quota), null tant que ce n'est pas chargé. */
export type StorageSummary = number | 'unlimited' | null
export interface ProfileTabSummaryData {
  exceptions: number
  /** null : réseaux pas encore chargés (ou en erreur). */
  networks: OpenCount | null
  rules: number
  storage: StorageSummary
}

/** Résumé sous le libellé d'un onglet (texte et valeurs pour t()) ; null : rien à montrer (zéro, aucun réseau, ou
 *  donnée pas encore chargée). */
export function profileTabSummary(tab: ProfileTab, d: ProfileTabSummaryData): [string, Record<string, number>] | null {
  switch (tab) {
    case 'apps': return d.exceptions ? [d.exceptions > 1 ? '{n} exceptions' : '1 exception', { n: d.exceptions }] : null
    case 'reseaux': return d.networks?.total ? ['{open} / {total}', { open: d.networks.open, total: d.networks.total }] : null
    case 'quotas': return d.rules ? [d.rules > 1 ? '{n} règles perso' : '1 règle perso', { n: d.rules }] : null
    case 'stockage': return d.storage === 'unlimited' ? ['sans limite', {}] : d.storage == null ? null : ['{percent} %', { percent: d.storage }]
  }
}
