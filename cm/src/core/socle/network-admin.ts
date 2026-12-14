// FICHIER COPIÉ depuis shared/cm-core/socle/network-admin.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Administration → fiche d'une personne, section « Réseaux » : accès à chaque réseau, natures permises et quotas,
// commune au site et à l'app (GET /api/cm/admin/users/{id}/platforms). Les réglages passent par les routes des
// fonctionnalités (exception par personne, défaut global) et des quotas. Sans interface ; libellés en français.
import type { McpFeatureState } from './mcp-access.ts'
import { NETWORK_IDS, isPlatformFeatureKey } from './networks.ts'

/** Accès d'une personne à un réseau : `effective` = ce qui s'applique ; `user_override` = son exception (null :
 *  aucune, le réglage global s'applique). */
export interface AdminNetworkAccess { effective: boolean; source: 'default' | 'user'; user_override: boolean | null }
/** Nature de publication sur ce réseau : `feature_key` = fonctionnalité `kind_*` qui la règle (null : toujours
 *  permise, comme la vidéo). */
export interface AdminNetworkKind { kind: string; feature_key: string | null; effective: boolean; user_override: boolean | null }
/** Quota d'une nature sur ce réseau, par compte et par 24 h : règle personnelle (`user`), globale, ou aucune.
 *  `global_max_posts` : limite des seules règles globales (absente : serveur qui ne l'envoie pas). */
export interface AdminNetworkQuota {
  kind: string; max_posts: number | null; scope: 'user' | 'global' | null; global_max_posts?: number | null
}
/** `mcp` : canal mcp du réseau ; `mcp_kinds` : canal mcp de chaque nature (null : toujours permise, comme la vidéo).
 *  Absents : serveur qui ne les envoie pas. */
export interface AdminNetwork {
  platform: string; label: string; access: AdminNetworkAccess; kinds: AdminNetworkKind[]; quotas: AdminNetworkQuota[]
  mcp?: McpFeatureState; mcp_kinds?: Record<string, McpFeatureState | null>
}

export const adminUserPlatformsPath = (userId: number): string => `/api/cm/admin/users/${userId}/platforms`

/** Réseaux dans l'ordre affiché partout ; un réseau que ce front ne connaît pas vient après, dans l'ordre reçu. */
export function sortAdminNetworks<N extends Pick<AdminNetwork, 'platform'>>(list: readonly N[]): N[] {
  const rank = (p: string) => { const i = (NETWORK_IDS as readonly string[]).indexOf(p); return i < 0 ? NETWORK_IDS.length : i }
  return list.map((n, i) => ({ n, i })).sort((x, y) => rank(x.n.platform) - rank(y.n.platform) || x.i - y.i).map(x => x.n)
}

/** Réglage d'une personne : suivre le défaut, ou une exception. */
export type OverrideChoice = 'default' | 'on' | 'off'
export const overrideChoice = (o: boolean | null | undefined): OverrideChoice => (o == null ? 'default' : o ? 'on' : 'off')
export const overrideValue = (c: OverrideChoice): boolean | null => (c === 'on' ? true : c === 'off' ? false : null)

/** D'où vient l'accès à un réseau. */
export function networkAccessSource(a: AdminNetworkAccess): string {
  if (a.source === 'user') return a.effective ? 'Exception : activé pour cette personne' : 'Exception : désactivé pour cette personne'
  return a.effective ? 'Réglage global : activé' : 'Réglage global : désactivé'
}

/** Réseaux (libellés, dans l'ordre reçu) où s'applique la fonctionnalité de nature `featureKey` : une nature se règle
 *  pour la personne, pas pour un réseau, et vaut sur chacun de ceux qui l'acceptent. */
export function kindNetworkLabels(networks: readonly Pick<AdminNetwork, 'label' | 'kinds'>[], featureKey: string): string[] {
  return networks.filter(n => n.kinds.some(k => k.feature_key === featureKey)).map(n => n.label)
}
/** Mention sous une nature réglable (texte et valeurs pour t()). */
export function kindScopeText(networks: readonly Pick<AdminNetwork, 'label' | 'kinds'>[], featureKey: string):
  [string, Record<string, string>] {
  return ['Réglage de la personne, valable sur : {networks}', { networks: kindNetworkLabels(networks, featureKey).join(', ') }]
}

/** Fonctionnalités réglées dans la section « Réseaux » plutôt que dans la carte de leur app. */
export const isNetworkFeatureKey = (key: string): boolean => isPlatformFeatureKey(key) || key.startsWith('kind_')

export const networkQuotaKey = (platform: string, kind: string): string => `${platform}:${kind}`

/** Champs « règle personnelle » : un par réseau × nature (vide : pas de règle personnelle). */
export function networkQuotaDraft(networks: readonly Pick<AdminNetwork, 'platform' | 'quotas'>[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const n of networks) for (const q of n.quotas) {
    out[networkQuotaKey(n.platform, q.kind)] = q.scope === 'user' && q.max_posts != null ? String(q.max_posts) : ''
  }
  return out
}

/** Ce qui s'applique sans règle personnelle (texte et valeurs pour t()). */
export function networkQuotaFallback(q: AdminNetworkQuota): [string, Record<string, number>] {
  const global = q.global_max_posts !== undefined ? q.global_max_posts : q.scope === 'global' ? q.max_posts : null
  if (global != null) return ['globale : {n}', { n: global }]
  return ['sans limite', {}]
}

const parse = (s: string | undefined): number | null | undefined => {
  const v = (s ?? '').trim()
  if (!v) return null
  return /^\d+$/.test(v) ? Number(v) : undefined
}
/** Règles à envoyer : les champs changés (vide → null, qui efface la règle personnelle). Un champ invalide : null en
 *  retour, rien ne part. */
export function networkQuotaChanges(before: Record<string, string>, draft: Record<string, string>):
  { platform: string; kind: string; max_posts: number | null }[] | null {
  const out: { platform: string; kind: string; max_posts: number | null }[] = []
  for (const key of Object.keys(draft)) {
    const next = parse(draft[key])
    if (next === undefined) return null
    if (next === parse(before[key])) continue
    const i = key.indexOf(':')
    out.push({ platform: key.slice(0, i), kind: key.slice(i + 1), max_posts: next })
  }
  return out
}
