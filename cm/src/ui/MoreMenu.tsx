import { useEffect, useRef, useState } from 'react'
import { t } from '../lib/i18n'

export function MoreMenu({ items }: { items: { label: string; onClick?: () => void; href?: string; danger?: boolean }[] }) {
  const [open, setOpen] = useState(false)
  const [up, setUp] = useState(false)   // trop près du bas de l'écran : le menu s'ouvre vers le haut
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open])
  if (!items.length) return null
  return (
    <div ref={box} style={{ position: 'relative' }}>
      <button type="button" className="btn btn-ghost icon-btn" aria-label={t('Plus d’actions')} aria-haspopup="menu" aria-expanded={open}
        onClick={() => { const r = box.current?.getBoundingClientRect(); setUp(!!r && window.innerHeight - r.bottom < 60 + items.length * 48); setOpen(o => !o) }}>
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>
      </button>
      {open && (
        <div className="menu-pop" role="menu" style={{ right: 0, left: 'auto', minWidth: 220, ...(up ? { top: 'auto', bottom: 'calc(100% + 8px)' } : {}) }}>
          {items.map(it => it.href
            ? <a key={it.label} className="menu-item" role="menuitem" href={it.href} target="_blank" rel="noreferrer" onClick={() => setOpen(false)}>{it.label}</a>
            : <button key={it.label} type="button" className="menu-item" role="menuitem" style={it.danger ? { color: 'var(--danger, #B91C1C)' } : undefined}
                      onClick={() => { setOpen(false); it.onClick?.() }}>{it.label}</button>)}
        </div>
      )}
    </div>
  )
}
