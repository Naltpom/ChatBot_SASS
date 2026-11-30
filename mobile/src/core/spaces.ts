// FICHIER COPIÉ depuis shared/cm-core/spaces.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles communes des « espaces » (jamais nommés ainsi dans l'interface) et du Drive, pour le site (cm/) et l'app
// (mobile/). Source unique : shared/cm-core/ (voir accounts.ts). Les bugs du 30/11/2026 venaient de règles écrites
// deux fois et différemment (le site montrait un espace perso vide, l'écran Stockage regardait le mauvais espace).
import type { StorageState } from './types'

/** Ce que ces règles lisent d'un espace (GET /api/cm/spaces ; le type Space de chaque projet convient). */
export interface SpaceLike {
  org_id: number | null
  accounts?: number
  owner?: boolean
  cm_role?: string
  storage?: { state?: StorageState | string | null; connected?: boolean; not_needed?: boolean } | null
}

const accountsOf = (s: SpaceLike | undefined) => s?.accounts ?? 0

/** Espace de MES comptes : l'unique équipe dont je suis propriétaire et administrateur et qui a des comptes, sinon
 *  mon espace perso s'il en a, sinon null (perso). C'est là que vont mes nouveaux comptes et que se lit mon Drive. */
export function mainSpace(spaces: SpaceLike[]): number | null {
  const perso = spaces.find(s => s.org_id == null)
  if (accountsOf(perso) > 0) return null
  const teams = spaces.filter(s => s.org_id != null && accountsOf(s) > 0 && s.owner && (s.cm_role ?? 'admin') === 'admin')
  return teams.length ? teams[0].org_id : null
}

/** Espace affiché par défaut (site) : celui gardé par le navigateur s'il existe encore et a des comptes, sinon celui
 *  de mes comptes. Un espace vide n'est jamais choisi tout seul. */
export function defaultSpace(spaces: SpaceLike[], kept: number | null | undefined): number | null {
  if (kept !== undefined && kept !== null) {
    const s = spaces.find(x => x.org_id === kept)
    if (s && accountsOf(s) > 0) return kept
  }
  return mainSpace(spaces)
}

/** Espace dont parle l'écran Stockage : celui demandé, sinon l'espace courant s'il a des comptes, sinon celui de mes
 *  comptes (avec « Tous », l'espace courant est souvent le perso, vide). */
export function driveSpace(spaces: SpaceLike[], current: number | null, asked?: number | null): number | null {
  if (asked !== undefined) return asked
  return accountsOf(spaces.find(s => s.org_id === current)) > 0 ? current : mainSpace(spaces)
}

/** Ce que l'interface doit signaler pour le Drive d'un espace : à relier (seulement s'il a des comptes), plein,
 *  presque plein, ou rien. */
export function driveAlert(space: SpaceLike | undefined): 'missing' | 'full' | 'almost_full' | null {
  const st = space?.storage?.state
  if (!space || !st || st === 'ok' || space.storage?.not_needed) return null
  if (st === 'missing') return accountsOf(space) > 0 ? 'missing' : null
  return st === 'full' ? 'full' : st === 'almost_full' ? 'almost_full' : null
}
