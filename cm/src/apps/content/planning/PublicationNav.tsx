// Rangée de la fiche Publication du planning : publication précédente et suivante, « k sur N », touches ← → dans la
// fiche et glisser de côté sur téléphone. Règles (liste, touches, zones qui gardent leur glisser) : publication-nav.ts.
import { useEffect, useId, useLayoutEffect, useRef, type RefObject } from 'react'
import { swipeDirection, type SwipeDirection } from '../../../core/apps/content/planning/planning-nav.ts'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { useOpenEdits } from './publication-editing'
import { keyDirection, SWIPE_OWNERS, type SheetNav } from './publication-nav.ts'

/** Touches ← → et glisser de côté dans la fiche qui contient `row`, passés à `go`. */
function useSheetGestures(row: RefObject<HTMLElement | null>, go: (dir: SwipeDirection) => void) {
  const latestGo = useRef(go)
  useLayoutEffect(() => { latestGo.current = go })
  useEffect(() => {
    const dlg = row.current?.closest('dialog')
    const box = row.current?.closest<HTMLElement>('.sheet')
    if (!dlg || !box) return
    // La visionneuse et les fenêtres ouvertes par-dessus sont d'autres <dialog> : leurs touches et gestes ne comptent pas.
    const own = (target: EventTarget | null): target is Element => target instanceof Element && target.closest('dialog') === dlg
    let start: { x: number; y: number } | null = null
    const onKey = (e: KeyboardEvent) => {
      const dir = own(e.target) ? keyDirection(e) : null
      if (!dir) return
      e.preventDefault()
      latestGo.current(dir)
    }
    const onStart = (e: TouchEvent) => {
      const p = e.touches[0]
      start = e.touches.length === 1 && own(e.target) && !e.target.closest(SWIPE_OWNERS) ? { x: p.clientX, y: p.clientY } : null
    }
    const onEnd = (e: TouchEvent) => {
      const s = start
      const p = e.changedTouches[0]
      start = null
      const dir = s && p ? swipeDirection(p.clientX - s.x, p.clientY - s.y) : null
      if (dir) latestGo.current(dir)
    }
    const onCancel = () => { start = null }
    // Sur le document : les gestionnaires React de la feuille (carrousel, visionneuse) ont déjà pu prendre la touche.
    document.addEventListener('keydown', onKey)
    box.addEventListener('touchstart', onStart, { passive: true })
    box.addEventListener('touchend', onEnd)
    box.addEventListener('touchcancel', onCancel)
    return () => {
      document.removeEventListener('keydown', onKey)
      box.removeEventListener('touchstart', onStart)
      box.removeEventListener('touchend', onEnd)
      box.removeEventListener('touchcancel', onCancel)
    }
  }, [row])
}

function NavArrow({ dir, label, off, describedBy, onClick }: {
  dir: SwipeDirection; label: string; off: boolean; describedBy: string | undefined; onClick: () => void
}) {
  return (
    <button type="button" className="pv-arrow" aria-label={label} title={label} aria-disabled={off}
            aria-describedby={describedBy} onClick={onClick}>
      <Icon name={dir === 'next' ? 'right' : 'left'} size={18} />
    </button>
  )
}

/** Inactive tant qu'une modification est ouverte dans la fiche. */
export function PublicationNav({ nav }: { nav: SheetNav }) {
  const row = useRef<HTMLDivElement>(null)
  const blocked = useOpenEdits() > 0
  const msgId = useId()
  const go = (dir: SwipeDirection) => {
    const move = dir === 'next' ? nav.next : nav.prev
    const el = row.current
    if (!move || blocked || !el) return
    const box = el.closest<HTMLElement>('.sheet')
    // Le contenu va être remonté : un focus resté dedans tomberait hors de la fiche.
    if (box && !el.contains(document.activeElement)) box.focus({ preventScroll: true })
    move()
    box?.scrollTo({ top: 0 })
  }
  useSheetGestures(row, go)
  const describedBy = blocked ? msgId : undefined
  return (
    <div ref={row} className="pub-nav">
      <NavArrow dir="prev" label={t('Publication précédente')} off={blocked || !nav.prev} describedBy={describedBy} onClick={() => go('prev')} />
      <div className="pub-nav-mid">
        <p className="pub-nav-count" aria-live="polite">{t('{k} sur {n}', { k: nav.index + 1, n: nav.total })}</p>
        {blocked && <p id={msgId} className="pub-nav-msg">{t('Enregistrez ou annulez la modification en cours pour changer de publication')}</p>}
      </div>
      <NavArrow dir="next" label={t('Publication suivante')} off={blocked || !nav.next} describedBy={describedBy} onClick={() => go('next')} />
    </div>
  )
}
