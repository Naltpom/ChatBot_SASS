// Panneau non modal (menu d'actions, cloche, choix des comptes affichés…) : popover natif si le navigateur le connaît
// (couche du dessus, jamais coupé par un parent ; clic dehors et Échap fermés par le navigateur), sinon écouteurs
// clic dehors et Échap. Position : ancrage CSS à l'élément de référence quand il est possible (attributs
// `data-pop-anchor` et `data-anchored`, règles dans un `@supports`), sinon calculée ici (variables `--pop-left`,
// `--pop-top`). Le panneau (`ref`) n'est rendu que pendant `open`. Règles pures : popover-logic.ts.
import { useId, useLayoutEffect, useRef, type RefObject } from 'react'
import type { Size } from './action-menu-logic.ts'
import { keepOpen, placePanel, popoverMode, type Placement, type Press } from './popover-logic.ts'

// React 18 rend l'attribut `popover` tel quel, mais ses types ne le connaissent pas.
declare module 'react' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- la fusion avec l'interface de React impose son paramètre
  interface HTMLAttributes<T> { popover?: 'auto' | 'manual' }
}

export type PopoverCloseReason = 'escape' | 'outside'
type Target = HTMLElement | null | RefObject<HTMLElement | null>
type PlaceFn = (size: Size, view: Size) => { left: number; top: number }

export interface PopoverOptions {
  onClose: (reason: PopoverCloseReason) => void
  /** Bouton (ou zone) qui ouvre le panneau : un appui dessus ne le ferme pas, son clic s'en charge. */
  trigger?: Target
  /** Élément de référence de la position (ancrage CSS si possible). */
  anchor?: Target
  /** L'ancrage CSS doit savoir retourner le panneau au-dessus (`position-try-fallbacks`). */
  flip?: boolean
  /** Position calculée, quand l'ancrage CSS manque. */
  place?: Placement | PlaceFn
  /** Sans popover natif, la feuille de style place le panneau dans son parent : aucune position calculée. */
  inline?: boolean
  /** Élément du panneau à focaliser à l'ouverture (sélecteur) : un `autoFocus` de React joue avant que le popover
   *  soit affiché, donc sans effet. */
  initialFocus?: string
}

const elementOf = (t: Target | undefined): HTMLElement | null => (t && 'current' in t ? t.current : t) ?? null

/** Valeur de l'attribut `popover` du panneau. */
export function usePopover(ref: RefObject<HTMLElement | null>, open: boolean, options: PopoverOptions): 'auto' | undefined {
  const opts = useRef(options)
  useLayoutEffect(() => { opts.current = options })
  const name = `--pop-${useId().replaceAll(/[^\w-]/g, '')}`
  const { native, anchored } = popoverMode(
    typeof HTMLElement !== 'undefined' && 'popover' in HTMLElement.prototype,
    c => typeof CSS !== 'undefined' && CSS.supports(c),
    { anchor: options.anchor != null, flip: !!options.flip },
  )

  useLayoutEffect(() => {
    const el = ref.current
    if (!open || !el) return
    const anchor = elementOf(opts.current.anchor)
    const linked = anchored && anchor ? anchor : null
    if (linked) {
      linked.setAttribute('data-pop-anchor', '')
      linked.style.setProperty('--pop-anchor', name)
      el.style.setProperty('--pop-anchor', name)
      el.setAttribute('data-anchored', '')
    }
    // React (StrictMode en développement) peut rejouer l'effet sur un panneau encore ouvert.
    if (native && !el.matches(':popover-open')) el.showPopover()
    const first = opts.current.initialFocus
    if (first) el.querySelector<HTMLElement>(first)?.focus()

    const place = () => {
      const p = opts.current.place
      if (linked || !p || (!native && opts.current.inline)) return
      const size = { w: el.offsetWidth, h: el.offsetHeight }, view = { w: window.innerWidth, h: window.innerHeight }
      const rect = elementOf(opts.current.anchor)?.getBoundingClientRect()
      const at = typeof p === 'function' ? p(size, view) : rect ? placePanel(rect, size, view, p) : null
      if (!at) return
      el.style.setProperty('--pop-left', `${at.left}px`)
      el.style.setProperty('--pop-top', `${at.top}px`)
    }
    place()

    let press: Press = 'none', escape = false
    let focused = document.activeElement instanceof HTMLElement && el.contains(document.activeElement) ? document.activeElement : null
    const onTrigger = (n: EventTarget | null) => n instanceof Node && !!elementOf(opts.current.trigger)?.contains(n)
    const down = (e: PointerEvent) => {
      escape = false
      press = onTrigger(e.target) ? 'trigger' : 'other'
      const outside = press !== 'trigger' && !(e.target instanceof Node && el.contains(e.target))
      // Le popover natif ne se ferme qu'au bouton principal : un clic droit ailleurs ferme aussi le panneau.
      if (outside && (!native || e.button !== 0)) opts.current.onClose('outside')
    }
    // Relâché sans appui vu depuis l'ouverture : l'appui a ouvert le panneau (clic droit, appui long), et le
    // navigateur le prendrait pour un clic dehors.
    const up = () => { if (press === 'none') press = 'stray' }
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      escape = true
      if (!native) opts.current.onClose('escape')
    }
    const toggle = (e: Event) => {
      if ((e as ToggleEvent).newState !== 'closed') return
      const esc = escape
      escape = false
      if (keepOpen(press, esc) && el.isConnected) {
        press = 'none'
        el.showPopover()
        const now = document.activeElement
        if (focused?.isConnected && (!now || now === document.body || el.contains(now))) focused.focus({ preventScroll: true })
        return
      }
      opts.current.onClose(esc ? 'escape' : 'outside')
    }
    const focusin = (e: FocusEvent) => { if (e.target instanceof HTMLElement) focused = e.target }

    document.addEventListener('pointerdown', down, true)
    document.addEventListener('pointerup', up, true)
    document.addEventListener('keydown', key, true)
    el.addEventListener('toggle', toggle)
    el.addEventListener('focusin', focusin)
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    return () => {
      document.removeEventListener('pointerdown', down, true)
      document.removeEventListener('pointerup', up, true)
      document.removeEventListener('keydown', key, true)
      el.removeEventListener('toggle', toggle)
      el.removeEventListener('focusin', focusin)
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
      if (linked) {
        linked.removeAttribute('data-pop-anchor')
        linked.style.removeProperty('--pop-anchor')
        el.removeAttribute('data-anchored')
      }
    }
  }, [ref, open, native, anchored, name])

  return native ? 'auto' : undefined
}
