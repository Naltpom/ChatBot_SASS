import type { BrickKind, Catalog } from '../../../core/apps/chain/rules/chain.ts'
import { t } from '../../../lib/i18n'
import { pickable } from '../../../core/apps/chain/rules/chain-editor.ts'

/** Choix d'une brique d'un type parmi celles du catalogue de la personne. */
export default function BlockPicker({ catalog, kind, label, onPick }: {
  catalog: Catalog; kind: BrickKind; label: string; onPick: (key: string) => void
}) {
  const bricks = pickable(catalog, kind)
  if (!bricks.length) return <span className="tiny muted">{t('Aucune brique disponible.')}</span>
  return (
    <select className="select" style={{ minHeight: 40, padding: '6px 12px', fontSize: 14 }} value="" aria-label={label}
            onChange={e => { if (e.target.value) onPick(e.target.value) }}>
      <option value="">{label}</option>
      {bricks.map(b => <option key={b.key} value={b.key}>{b.label}</option>)}
    </select>
  )
}
