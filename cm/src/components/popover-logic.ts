// Panneau non modal (popover.ts) : règles pures, testées sous Node (popover-logic.test.ts).
//   - popoverMode : popover natif et ancrage CSS selon ce que sait le navigateur ;
//   - keepOpen : fermeture native à refuser (appui commencé sur le bouton du panneau, ou avant son ouverture) ;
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

/** Dernier appui depuis l'ouverture : aucun, sur le bouton (ou la zone) du panneau, ailleurs, ou relâché sans appui
 *  vu (appui commencé avant l'ouverture : clic droit, appui long). */
export type Press = 'none' | 'trigger' | 'other' | 'stray'

/** Fermeture native par clic dehors à annuler : le clic du bouton referme lui-même le panneau, et un appui commencé
 *  avant l'ouverture n'est pas un clic dehors. Échap ferme toujours. */
export function keepOpen(press: Press, escape: boolean): boolean {
  return !escape && (press === 'trigger' || press === 'stray')
}

/** Sous l'élément de référence : aligné sur son bord droit (`end`, comme le menu d'actions : au-dessus s'il manque
 *  de place, jamais hors de la fenêtre), ou sur son bord gauche décalé de `offset` (`start`). */
export interface Placement { align: 'start' | 'end'; gap: number; offset?: number }

export function placePanel(rect: Rect, size: Size, view: Size, p: Placement): { left: number; top: number } {
  if (p.align === 'end') return placeMenu({ rect }, size, view, p.gap)
  return { left: rect.left + (p.offset ?? 0), top: rect.bottom + p.gap }
}
