// Panneau non modal (popover.ts) : règles pures, testées sous Node (popover-logic.test.ts).
//   - popoverMode : popover natif et ancrage CSS selon ce que sait le navigateur ;
//   - anchorFits : panneau ancré gardé seulement à distance du bord gauche de la fenêtre ;
//   - keepOpen : fermeture native à refuser (appui commencé avant l'ouverture du panneau) ;
//   - placePanel : position calculée quand l'ancrage CSS manque.
import { placeMenu, type Rect, type Size } from './action-menu-logic.ts'

/** Même texte que le `@supports` des règles d'ancrage (styles.css, promo.css, launch.css) : le JS ne marque un
 *  panneau « ancré » que si ces règles s'appliquent. */
export const ANCHOR_SUPPORTS = '(anchor-name: --a) and (position-anchor: --a) and (top: anchor(bottom))'
/** Retournement au-dessus du bouton quand la place manque en dessous (menu d'actions). */
export const FLIP_SUPPORTS = '(position-try-fallbacks: flip-block)'

export interface PopoverMode { native: boolean; anchored: boolean }

/** `hasPopover` : `'popover' in HTMLElement.prototype` ; `supports` : `CSS.supports`. L'ancrage CSS demande le popover
 *  natif (le panneau passe dans la couche du dessus) et un élément de référence. */
export function popoverMode(hasPopover: boolean, supports: (condition: string) => boolean, want: { anchor: boolean; flip: boolean }): PopoverMode {
  const anchored = hasPopover && want.anchor && supports(ANCHOR_SUPPORTS) && (!want.flip || supports(FLIP_SUPPORTS))
  return { native: hasPopover, anchored }
}

/** Marge au bord de la fenêtre, la même que `placeMenu`. */
export const EDGE_MARGIN = 8

/** Bord gauche d'un panneau ancré, mesuré après l'affichage : en deçà de la marge, position calculée. L'ancrage CSS
 *  garde la marge à droite (`max(8px, anchor(right))`) ; à gauche il faudrait `@position-try`, hors de la cible. */
export function anchorFits(left: number): boolean {
  return left >= EDGE_MARGIN
}

/** Dernier appui depuis l'ouverture : aucun, sur le bouton du panneau, ailleurs, ou relâché sans appui vu (appui
 *  commencé avant l'ouverture : clic droit, appui long, Ctrl+clic sur Mac). */
export type Press = 'none' | 'trigger' | 'other' | 'stray'

/** Fermeture native à annuler : le navigateur prend le relâché d'un appui commencé avant l'ouverture pour un clic
 *  dehors. Le bouton du panneau, invoqueur natif, n'a pas besoin de ce recours. Échap ferme toujours. */
export function keepOpen(press: Press, escape: boolean): boolean {
  return !escape && press === 'stray'
}

/** Sous l'élément de référence : aligné sur son bord droit (`end`, comme le menu d'actions : au-dessus s'il manque
 *  de place, jamais hors de la fenêtre), ou sur son bord gauche décalé de `offset` (`start`). */
export interface Placement { align: 'start' | 'end'; gap: number; offset?: number }

export function placePanel(rect: Rect, size: Size, view: Size, p: Placement): { left: number; top: number } {
  if (p.align === 'end') return placeMenu({ rect }, size, view, p.gap)
  return { left: rect.left + (p.offset ?? 0), top: rect.bottom + p.gap }
}
