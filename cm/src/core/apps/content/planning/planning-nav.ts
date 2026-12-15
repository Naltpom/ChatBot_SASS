// FICHIER COPIÉ depuis shared/cm-core/apps/content/planning/planning-nav.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Passage d'une publication du planning à la précédente ou à la suivante (fiche du site et de l'app), sans interface.

export interface ListPosition<K> {
  index: number
  total: number
  prev: K | null
  next: K | null
}

/** Place de `current` dans `keys`. `null` si la clé n'y est pas. Pas de boucle : `prev` est `null` sur la première,
 *  `next` sur la dernière, les deux sur un élément seul. */
export function listPosition<K>(keys: readonly K[], current: K): ListPosition<K> | null {
  const index = keys.indexOf(current)
  if (index < 0) return null
  return {
    index,
    total: keys.length,
    prev: index > 0 ? keys[index - 1] : null,
    next: index < keys.length - 1 ? keys[index + 1] : null,
  }
}

/** Déplacement horizontal minimal du glisser, en px. */
export const SWIPE_MIN_DX = 60
/** Le glisser doit être nettement horizontal pour ne pas prendre un défilement vertical pour un changement de fiche. */
export const SWIPE_AXIS_RATIO = 1.5

export type SwipeDirection = 'next' | 'prev'

/** Sens d'un glisser terminé (`dx`, `dy` : fin moins début, en px) : vers la gauche = suivante, vers la droite =
 *  précédente ; `null` s'il est trop court ou trop vertical. */
export function swipeDirection(dx: number, dy: number): SwipeDirection | null {
  if (Math.abs(dx) <= SWIPE_MIN_DX || Math.abs(dx) <= SWIPE_AXIS_RATIO * Math.abs(dy)) return null
  return dx < 0 ? 'next' : 'prev'
}
