import { compatibleVars, type Field, type Variable } from '../../core/chain-form.ts'
import { t } from '../../i18n'

/** Variables compatibles avec le champ ; en choisir une l'insère sous la forme `{{nom}}`. */
export default function VariableMenu({ field, vars, onPick }: { field: Field; vars: readonly Variable[]; onPick: (name: string) => void }) {
  const offered = compatibleVars(field, vars)
  if (!offered.length) return null
  return (
    <select className="select" style={{ minHeight: 36, padding: '4px 10px', fontSize: 13.5, width: 'auto' }} value=""
            aria-label={t('Insérer une variable dans « {field} »', { field: field.label })}
            onChange={e => { if (e.target.value) onPick(e.target.value) }}>
      <option value="">{t('Variable…')}</option>
      {offered.map(v => <option key={v.name} value={v.name}>{`{{${v.name}}}`}</option>)}
    </select>
  )
}
