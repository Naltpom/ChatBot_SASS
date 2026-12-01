// FICHIER COPIÉ depuis shared/cm-core/spaces.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Tiroirs de comptes (jamais nommés ainsi dans l'interface), pour le site (cm/) et l'app (mobile/). Source unique :
// shared/cm-core/ (voir accounts.ts).
//
// Depuis la fusion du 01/12/2026 (docs/CM_FUSION_SPEC.md), chaque personne a UN seul tiroir : ses comptes, ses
// groupes, son Drive. L'API garde le champ `org_id` pour désigner un tiroir, avec ce sens :
//   - `null`  : mon tiroir (toujours le mien pour connecter un compte, relier un Drive, créer un groupe) ;
//   - `-N`    : le tiroir de la personne N, qui m'a partagé au moins un groupe (« Comptes de <nom> ») ;
//   - `N > 0` : ancien identifiant d'équipe (anciennes versions, routines), traduit par le serveur ; jamais choisi
//               par l'interface.
// Plus de « meilleur espace » à deviner : sans sélection, on agit dans mon tiroir (pendant la transition, l'équipe
// qui porte encore mes comptes : `homeSpace`).
import type { StorageState } from './types'

/** Ce que ces règles lisent d'un tiroir (GET /api/cm/spaces ; le type Space de chaque projet convient). */
export interface SpaceLike {
  org_id: number | null
  name?: string | null
  owner?: boolean
  owner_name?: string | null
  accounts?: number
  cm_role?: string
  storage?: { state?: StorageState | string | null; connected?: boolean; not_needed?: boolean } | null
}

/** Mon tiroir dans la liste (le premier sans identifiant), s'il est connu. */
export const myDrawer = <S extends SpaceLike>(spaces: S[]): S | undefined => spaces.find(s => s.org_id == null)

/** Tiroir où ranger et régler MES comptes (nouveau compte connecté, compte transféré ou repris, Drive, dossiers de la
 *  bibliothèque) : mon tiroir. TRANSITION, jusqu'à la migration (docs/CM_FUSION_SPEC.md, étape 2) : si mon tiroir n'a
 *  aucun compte et qu'UNE seule équipe dont je suis propriétaire en a (ancien identifiant > 0), c'est elle qui porte
 *  mes comptes, mon Drive et mes dossiers : on la prend. Sinon un compte connecté arriverait seul dans mon tiroir
 *  vide, avec un autre Drive (bug Threads du 30/11/2026). Après la migration, aucune équipe n'a plus de comptes et
 *  cette règle rend toujours mon tiroir (à retirer au ménage, étape 6). */
export function homeSpace<S extends SpaceLike>(spaces: S[]): S | undefined {
  const mine = myDrawer(spaces)
  if ((mine?.accounts ?? 0) > 0) return mine
  const teams = spaces.filter(s => s.owner && s.org_id != null && s.org_id > 0 && (s.accounts ?? 0) > 0)
  return teams.length === 1 ? teams[0] : mine
}

/** Identifiant du tiroir de `homeSpace` (null : le mien). */
export const homeDrawer = (spaces: SpaceLike[]): number | null => homeSpace(spaces)?.org_id ?? null

/** Vrai si ce tiroir est à moi : le mien (`null`), ou une équipe dont je suis propriétaire (transition). Faux pour le
 *  tiroir d'une autre personne, ou un identifiant que je ne vois pas. */
export function ownDrawer(spaces: SpaceLike[], org: number | null | undefined): boolean {
  if (org == null) return true
  return !!spaces.find(s => s.org_id === org)?.owner
}

/** Vrai pour le tiroir d'une autre personne (identifiant négatif, ou ancien identifiant d'équipe d'un autre). */
export const isShared = (org: number | null | undefined, spaces: SpaceLike[] = []): boolean => {
  if (org == null) return false
  const s = spaces.find(x => x.org_id === org)
  return s ? !s.owner : true
}

const PREFIX = /^\s*comptes de\s+/i
/** Nom de la personne propriétaire d'un tiroir partagé avec moi (« Nathan »), sinon null (le mien, ou inconnu). Le
 *  serveur donne `owner_name` ; à défaut on retire « Comptes de » du nom du tiroir. */
export function ownerName(space: SpaceLike | undefined): string | null {
  if (!space || space.org_id == null || space.owner) return null
  const n = (space.owner_name || (space.name || '').replace(PREFIX, '')).trim()
  return n || null
}

/** Identifiant de tiroir lu dans une adresse ou une valeur gardée (« perso », « -12 », « 3 ») : null pour le mien,
 *  undefined si la valeur est absente ou illisible. Les identifiants négatifs sont acceptés. */
export function parseDrawer(v: string | null | undefined): number | null | undefined {
  if (v == null) return undefined
  const s = String(v).trim()
  if (s === 'perso' || s === 'null' || s === 'me') return null
  if (!/^-?\d{1,10}$/.test(s)) return undefined
  const n = Number(s)
  return n === 0 ? undefined : n
}

/** Clé d'un tiroir pour une mémoire locale ou un cache (« perso », « -12 »). */
export const drawerKey = (org: number | null | undefined) => (org == null ? 'perso' : String(org))

/** Ce que l'interface doit signaler pour mon Drive (lire `homeSpace(spaces)`) : à relier (seulement si j'ai des
 *  comptes à moi), plein, presque plein, ou rien. Le Drive d'un tiroir partagé avec moi est l'affaire de son
 *  propriétaire : jamais signalé. Une équipe dont je suis propriétaire (transition) est à moi : signalée. */
export function driveAlert(space: SpaceLike | undefined): 'missing' | 'full' | 'almost_full' | null {
  const st = space?.storage?.state
  if (!space || (space.org_id != null && !(space.org_id > 0 && space.owner)) || !st || st === 'ok' || space.storage?.not_needed) return null
  if (st === 'missing') return (space.accounts ?? 0) > 0 ? 'missing' : null
  return st === 'full' ? 'full' : st === 'almost_full' ? 'almost_full' : null
}
