// Image ou carrousel en plein écran (fiche Publication) : <dialog> modal, glisser ou flèches pour changer de diapo,
// fermeture par ✕, Échap ou le bouton retour du téléphone ; le focus revient à ce qui l'a ouvert.
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { slideView } from './post-preview-logic.ts'

/** `src` null : fichier perdu partout. */
export interface LightboxSlide { src: string | null; mime: string | null; alt: string }

const reducedMotion = () => typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** Piste défilante à cran (scroll-snap) : diapo visible suivie par IntersectionObserver, `go` y amène. */
export function useSnapIndex(count: number, start = 0) {
  const track = useRef<HTMLDivElement>(null)
  const [index, setIndex] = useState(start)
  useEffect(() => {
    const el = track.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(entries => {
      for (const e of entries) if (e.isIntersecting) setIndex(Number((e.target as HTMLElement).dataset.index ?? 0))
    }, { root: el, threshold: 0.6 })
    for (const c of Array.from(el.children)) io.observe(c)
    return () => io.disconnect()
  }, [count])
  const go = (i: number, smooth = true) => {
    const slide = track.current?.children[Math.max(0, Math.min(count - 1, i))]
    slide?.scrollIntoView({ block: 'nearest', inline: 'start', behavior: smooth && !reducedMotion() ? 'smooth' : 'auto' })
  }
  return { track, index, go }
}

/** Touches ← → d'une piste (sens de lecture de la page). */
export function snapKeys(e: KeyboardEvent, index: number, go: (i: number) => void) {
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
  const rtl = getComputedStyle(e.currentTarget).direction === 'rtl'
  e.preventDefault()
  go(index + ((e.key === 'ArrowRight') !== rtl ? 1 : -1))
}

export function PostLightbox({ slides, start = 0, label, onClose }: { slides: readonly LightboxSlide[]; start?: number; label: string; onClose: () => void }) {
  const dlg = useRef<HTMLDialogElement>(null)
  const closeBtn = useRef<HTMLButtonElement>(null)
  const { track, index, go } = useSnapIndex(slides.length, start)
  const first = useRef(start)
  useEffect(() => {
    const d = dlg.current
    const opener = document.activeElement as HTMLElement | null
    if (d && !d.open) d.showModal()
    // Après showModal() : l'ouverture modale met sinon le focus sur le premier élément focalisable (une vidéo).
    closeBtn.current?.focus()
    track.current?.children[first.current]?.scrollIntoView({ block: 'nearest', inline: 'start' })
    return () => { if (d?.open) d.close(); opener?.focus?.() }
  }, [track])
  const many = slides.length > 1
  return (
    <dialog ref={dlg} className="pv-lightbox" aria-label={label}
            onCancel={e => { e.preventDefault(); onClose() }}
            // Échap ne doit fermer que la visionneuse, pas la fiche ouverte dessous.
            onKeyDown={e => { if (e.key === 'Escape') e.stopPropagation(); else snapKeys(e, index, go) }}>
      <div ref={track} className="pv-lightbox-track">
        {slides.map((s, i) => {
          const look = slideView(s, i, index, null).look
          return (
            <div key={i} className="pv-lightbox-slide" data-index={i}>
              {look === 'image' ? <img src={s.src ?? undefined} alt={s.alt} loading={Math.abs(i - start) > 1 ? 'lazy' : undefined}
                                          fetchPriority={i === start ? 'high' : 'low'} />
                : look === 'video' ? <video src={s.src ?? undefined} controls playsInline preload="metadata" aria-label={s.alt} />
                : look === 'video-icon' ? <span className="pv-audio-icon" aria-hidden="true"><Icon name="video" size={48} /></span>
                : <p className="pv-missing">{t('Fichier plus disponible')}</p>}
            </div>
          )
        })}
      </div>
      <button type="button" className="pv-lightbox-x" aria-label={t('Fermer')} onClick={onClose} ref={closeBtn}><Icon name="close" size={22} /></button>
      {many && <>
        <button type="button" className="pv-arrow pv-arrow-prev" aria-label={t('Diapo précédente')} disabled={index === 0} onClick={() => go(index - 1)}><Icon name="left" size={22} /></button>
        <button type="button" className="pv-arrow pv-arrow-next" aria-label={t('Diapo suivante')} disabled={index === slides.length - 1} onClick={() => go(index + 1)}><Icon name="right" size={22} /></button>
        <p className="pv-count" aria-live="polite">{t('{k} sur {n}', { k: index + 1, n: slides.length })}</p>
      </>}
    </dialog>
  )
}
