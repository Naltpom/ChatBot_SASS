// Menu d'actions (ActionMenu.tsx) : règles pures, testées sous Node (action-menu-logic.test.ts).
//   - placeMenu : où poser le menu (sous son bouton, au-dessus s'il manque de place ; au point d'un clic droit), sans
//     jamais sortir de la fenêtre ;
//   - menuKeyStep : déplacement au clavier dans le menu (bouton de menu WAI-ARIA : flèches en boucle, Début / Fin) ;
//   - opensMenu : touches qui ouvrent le menu depuis son bouton (↓ : premier élément, ↑ : dernier) ;
//   - fromKeyboard : un `contextmenu` venu du clavier (touche Menu, Maj+F10) et non de la souris ou du doigt.

export interface Rect { left: number; top: number; right: number; bottom: number }
/** Ancré à un élément (bouton « ⋯ », carte) ou posé à un point (clic droit, appui long Android). */
export type MenuAt = { rect: Rect } | { x: number; y: number }
export interface Size { w: number; h: number }

/** Coin haut-gauche du menu, en coordonnées de la fenêtre (position: fixed). Ancré : aligné sur le bord droit de
 *  l'élément, en dessous ; au-dessus s'il manque de place en dessous et qu'il y en a au-dessus. Point : en bas à
 *  droite du point, retourné vers la gauche / le haut près des bords. Toujours à `margin` px des bords au moins. */
export function placeMenu(at: MenuAt, size: Size, view: Size, gap = 4, margin = 8): { left: number; top: number } {
  const clamp = (v: number, max: number) => Math.max(margin, Math.min(v, max - margin))
  let left: number, top: number
  if ('rect' in at) {
    left = at.rect.right - size.w
    top = at.rect.bottom + gap
    if (top + size.h > view.h - margin && at.rect.top - gap - size.h >= margin) top = at.rect.top - gap - size.h
  } else {
    left = at.x + size.w > view.w - margin ? at.x - size.w : at.x
    top = at.y + size.h > view.h - margin ? at.y - size.h : at.y
  }
  return { left: clamp(left, view.w - size.w), top: clamp(top, view.h - size.h) }
}

/** Nouvel élément actif après une touche (null : touche sans effet de déplacement). */
export function menuKeyStep(key: string, index: number, count: number): number | null {
  if (count <= 0) return null
  if (key === 'ArrowDown') return (index + 1) % count
  if (key === 'ArrowUp') return (index - 1 + count) % count
  if (key === 'Home' || key === 'PageUp') return 0
  if (key === 'End' || key === 'PageDown') return count - 1
  return null
}

/** Touche sur le bouton « ⋯ » : 'first' (Entrée, Espace, ↓), 'last' (↑), null (rien). Entrée et Espace passent
 *  aussi par le clic du bouton : seules les flèches sont à traiter à part. */
export function opensMenu(key: string): 'first' | 'last' | null {
  if (key === 'ArrowDown') return 'first'
  if (key === 'ArrowUp') return 'last'
  return null
}

/** `contextmenu` déclenché au clavier : coordonnées nulles (Firefox, Safari) ou pointerType vide (Chrome). */
export function fromKeyboard(e: { clientX: number; clientY: number; pointerType?: string }): boolean {
  return (e.clientX === 0 && e.clientY === 0) || e.pointerType === ''
}
