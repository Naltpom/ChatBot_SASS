import type { BrickKind, Catalog } from '../../core/chain.ts'
import { t } from '../../i18n'
import { pickerBricks } from './editor-logic'

/** Choix d'une brique d'un type ; une brique coupée est montrée, jamais ajoutable. */
export default function BlockPicker({ catalog, kind, label, onPick }: {
  catalog: Catalog; kind: BrickKind; label: string; onPick: (key: string) => void
}) {
  const { open, cut } = pickerBricks(catalog, kind)
  if (!open.length && !cut.length) return <span className="tiny muted">{t('Aucune brique disponible.')}</span>
  return (
    <select className="select" style={{ minHeight: 40, padding: '6px 12px', fontSize: 14 }} value="" aria-label={label}
            onChange={e => { if (e.target.value) onPick(e.target.value) }}>
      <option value="">{label}</option>
      {open.map(b => <option key={b.key} value={b.key}>{b.label}</option>)}
      {cut.map(b => <option key={b.key} value={b.key} disabled>{t('{label} (coupée)', { label: b.label })}</option>)}
    </select>
  )
}
