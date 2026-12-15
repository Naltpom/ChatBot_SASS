// Menu d'actions flottant (bouton « ⋯ », clic droit, touche Menu / Maj+F10) : un seul composant pour tout le site.
// Panneau non modal (popover.ts : couche du dessus, ou rendu dans <body> en position fixe ; jamais coupé par une
// colonne ou une liste qui défile), posé sous son bouton (au-dessus s'il manque de place) ou au point du clic droit.
// Clavier comme un bouton de menu WAI-ARIA : focus sur le premier élément (ou le dernier, ouvert par ↑), ↑ ↓ en
// boucle, Début / Fin, Entrée / Espace choisissent, Échap ferme (le parent rend le focus au bouton d'origine), Tab
// ferme. Se ferme aussi au clic à côté, au défilement et au redimensionnement. Élément occupé (en attente) :
// aria-disabled + `busyLabel`, les autres sont désactivés. Élément grisé (`disabled`) : aria-disabled, jamais choisi,
// son motif à la place de la sous-ligne. Règles pures : action-menu-logic.ts.
import { Fragment, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Icon, type IconName } from './ui'
import { menuKeyStep, placeMenu } from './action-menu-logic.ts'
import { usePopover } from './popover'

export interface ActionMenuItem {
  id: string
  label: string
  /** Sous-ligne (ex. plateformes concernées). */
  detail?: string
  icon?: IconName
  /** Geste qui retire ou efface : rouge, séparé des autres. */
  danger?: boolean
  /** Élément grisé : son motif, affiché sous le libellé. */
  disabled?: string
}
/** Où poser le menu : sous un élément (ancré), ou au point d'un clic droit. */
export type MenuPlace = { anchor: HTMLElement } | { x: number; y: number }
export type MenuCloseReason = 'escape' | 'tab' | 'outside' | 'scroll' | 'resize'

export function ActionMenu({ id, labelledBy, label, items, place, initial = 'first', busy, busyLabel, ignore, onSelect, onClose }: {
  id: string
  /** id du bouton qui ouvre le menu (sinon `label`). */
  labelledBy?: string
  label?: string
  items: ActionMenuItem[]
  place: MenuPlace
  initial?: 'first' | 'last'
  /** Élément en attente (son id). */
  busy?: string | null
  busyLabel?: string
  /** Élément dont un clic ne ferme pas le menu (son bouton « ⋯ », qui le referme lui-même). */
  ignore?: HTMLElement | null
  onSelect: (id: string) => void
  onClose: (reason: MenuCloseReason) => void
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const [active, setActive] = useState(initial === 'last' ? Math.max(0, items.length - 1) : 0)
  const close = useRef(onClose)
  useLayoutEffect(() => { close.current = onClose })
  const anchor = 'anchor' in place ? place.anchor : null
  const box = useRef<HTMLDivElement>(null)
  const popover = usePopover(box, true, {
    onClose: reason => close.current(reason), trigger: ignore, anchor, flip: true,
    place: (size, view) => placeMenu('anchor' in place ? { rect: place.anchor.getBoundingClientRect() } : place, size, view),
  })

  useEffect(() => { refs.current[active]?.focus({ preventScroll: true }) }, [active])

  useEffect(() => {
    const scroll = (e: Event) => { if (!(e.target instanceof Node && box.current?.contains(e.target))) close.current('scroll') }
    const resize = () => close.current('resize')
    window.addEventListener('scroll', scroll, true)
    window.addEventListener('resize', resize)
    return () => {
      window.removeEventListener('scroll', scroll, true)
      window.removeEventListener('resize', resize)
    }
  }, [])

  const onKeyDown = (e: React.KeyboardEvent) => {
    // Pas de preventDefault : le parent rend le focus au bouton d'origine, puis Tab continue depuis lui.
    if (e.key === 'Tab') { close.current('tab'); return }
    const n = menuKeyStep(e.key, active, items.length)
    if (n != null) { e.preventDefault(); setActive(n) }
  }

  return createPortal(
    <div ref={box} id={id} popover={popover} role="menu" aria-labelledby={labelledBy} aria-label={labelledBy ? undefined : label} aria-busy={busy ? true : undefined}
         className="menu-pop action-menu" onKeyDown={onKeyDown} onContextMenu={e => e.preventDefault()}>
      {items.map((it, i) => {
        const off = !!busy || !!it.disabled
        return (
          <Fragment key={it.id}>
            {it.danger && i > 0 && <hr className="menu-sep" />}
            <button ref={el => { refs.current[i] = el }} type="button" role="menuitem" tabIndex={i === active ? 0 : -1}
                    className={`menu-item${it.danger ? ' danger' : ''}`} aria-disabled={off || undefined}
                    onFocus={() => setActive(i)} onClick={() => { if (!off) onSelect(it.id) }}>
              {it.icon && <Icon name={it.icon} size={18} />}
              <span className="action-menu-text">
                <span>{it.label}</span>
                {busy === it.id ? <span className="tiny muted">{busyLabel}</span> : it.disabled ? <span className="tiny muted">{it.disabled}</span>
                  : it.detail ? <span className="tiny muted">{it.detail}</span> : null}
              </span>
            </button>
          </Fragment>
        )
      })}
    </div>,
    document.body,
  )
}
