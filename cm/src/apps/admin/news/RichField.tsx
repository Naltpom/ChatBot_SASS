import { useRef } from 'react'
import { wrapSelection } from '../../../core/socle/news-draft.ts'
import { t } from '../../../lib/i18n'
import { Icon } from '../../../ui/ui'
import { Swatches } from './Swatches'

/** Champ de texte long avec les boutons Gras, Liste, Lien et Couleur, qui écrivent la syntaxe autour de la sélection. */
export function RichField({ label, value, onChange, hint, tools = true }: {
  label: string; value: string; onChange: (v: string) => void; hint?: string; tools?: boolean
}) {
  const area = useRef<HTMLTextAreaElement>(null)
  const wrap = (before: string, after: string) => {
    const el = area.current
    if (!el) return
    const next = wrapSelection(value, el.selectionStart, el.selectionEnd, before, after, t('texte'))
    onChange(next.value)
    // La sélection se pose une fois la nouvelle valeur affichée par React.
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(next.start, next.end) })
  }
  const newLine = () => {
    const at = area.current?.selectionStart ?? 0
    return at > 0 && value[at - 1] !== '\n' ? '\n- ' : '- '
  }
  return (
    <div className="field">
      {tools && (
        <div className="adm-tools" role="toolbar" aria-label={t('Mise en forme')}>
          <button type="button" className="btn btn-sm" onClick={() => wrap('**', '**')}><strong>{t('Gras')}</strong></button>
          <button type="button" className="btn btn-sm" onClick={() => wrap(newLine(), '')}><Icon name="list" size={16} />{t('Liste')}</button>
          <button type="button" className="btn btn-sm" onClick={() => wrap('[', '](/comptes)')}><Icon name="link" size={16} />{t('Lien')}</button>
          <Swatches label={t('Couleur du texte sélectionné')} onPick={c => c && wrap('[', `](#${c})`)} />
        </div>
      )}
      <textarea ref={area} className="input textarea adm-body" aria-label={label} placeholder={label} value={value} maxLength={4000} onChange={e => onChange(e.target.value)} />
      {hint && <span className="field-hint">{hint}</span>}
    </div>
  )
}
