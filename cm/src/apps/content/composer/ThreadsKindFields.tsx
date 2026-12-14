// Saisie du sondage, du texte long et du fil Threads : la légende (question, texte affiché ou premier post), puis les
// choix, le texte long ou les suites. Composant contrôlé, logique dans threads-kind-logic.ts.
import { threadsLength } from '../../../core/socle/platforms'
import { THREADS_POLL_CHOICE_COUNTER, threadsPollChoiceLength, type ThreadsKindLimits, type ThreadsTextKind } from '../../../core/apps/content/composer/threads-kinds'
import { Icon } from '../../../ui/ui'
import { num } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import {
  addChoice, addSuite, canAddChoice, canAddSuite, canRemoveChoice, canRemoveSuite, moveSuite, removeChoice, removeSuite,
  setChoice, setSuite, type ThreadsKindValue,
} from './threads-kind-logic'

interface Props {
  kind: ThreadsTextKind
  text: string
  onText: (text: string) => void
  value: ThreadsKindValue
  onChange: (value: ThreadsKindValue) => void
  limits: ThreadsKindLimits
  busy: boolean
  /** Phrase sous la légende (Nouvelle publication : même saisie pour tous les comptes Threads). */
  hint?: string
}

/** `bytes` : choix de sondage, que Threads compte en octets UTF-8. */
function Counter({ text, max, bytes }: { text: string; max: number; bytes?: boolean }) {
  const n = bytes ? threadsPollChoiceLength(text) : threadsLength(text)
  const vars = { n: num(n), max: num(max) }
  return (
    <span className="field-hint" style={{ color: n > max ? 'var(--danger)' : undefined }}>
      {bytes ? t(THREADS_POLL_CHOICE_COUNTER, vars) : t('{n} / {max} caractères.', vars)}
    </span>
  )
}

function TextLabel({ kind, text, onText, limits, busy, hint }: Omit<Props, 'value' | 'onChange'>) {
  const label = kind === 'poll' ? t('Question du sondage') : kind === 'long_text' ? t('Texte affiché') : t('Premier post')
  const placeholder = kind === 'poll' ? t('La question posée')
    : kind === 'long_text' ? t('Le texte affiché au-dessus du texte long') : t('Le premier post du fil')
  return (
    <label className="field">{label}
      <textarea className="textarea" value={text} rows={3} disabled={busy} onChange={e => onText(e.target.value)} placeholder={placeholder} />
      <Counter text={text} max={limits.text} />
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  )
}

function PollChoices({ value, onChange, limits, busy }: Pick<Props, 'value' | 'onChange' | 'limits' | 'busy'>) {
  const removable = canRemoveChoice(value, limits)
  return (
    <fieldset className="col" style={{ gap: 8 }}>
      <legend className="sr-only">{t('Choix du sondage')}</legend>
      {value.choices.map((c, i) => (
        <div key={i} className="row-nw" style={{ gap: 8, alignItems: 'flex-end' }}>
          <label className="field grow">{t('Choix {n}', { n: i + 1 })}
            <input className="input" value={c} disabled={busy} onChange={e => onChange(setChoice(value, i, e.target.value))} />
            <Counter text={c} max={limits.pollChoice} bytes />
          </label>
          {removable && (
            <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={t('Retirer le choix {n}', { n: i + 1 })}
                    onClick={() => onChange(removeChoice(value, i, limits))}><Icon name="close" size={14} /></button>
          )}
        </div>
      ))}
      {canAddChoice(value, limits)
        ? <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} disabled={busy} onClick={() => onChange(addChoice(value, limits))}>
            <Icon name="plus" size={14} />{t('Ajouter un choix')}
          </button>
        : <span className="field-hint">{t('Pas plus de {max} choix.', { max: limits.pollChoicesMax })}</span>}
    </fieldset>
  )
}

function SuiteRow({ index, value, onChange, limits, busy }: Pick<Props, 'value' | 'onChange' | 'limits' | 'busy'> & { index: number }) {
  const n = index + 1, last = index === value.suites.length - 1
  return (
    <div className="col" style={{ gap: 4 }}>
      <label className="field">{t('Suite {n}', { n })}
        <textarea className="textarea" rows={3} value={value.suites[index]} disabled={busy} placeholder={t('Le texte de cette suite')}
                  onChange={e => onChange(setSuite(value, index, e.target.value))} />
        <Counter text={value.suites[index]} max={limits.text} />
      </label>
      <div className="row-nw" style={{ gap: 4 }}>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy || index === 0} aria-label={t('Monter la suite {n}', { n })}
                onClick={() => onChange(moveSuite(value, index, -1))}><Icon name="up" size={14} /></button>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy || last} aria-label={t('Descendre la suite {n}', { n })}
                onClick={() => onChange(moveSuite(value, index, 1))}><Icon name="down" size={14} /></button>
        {canRemoveSuite(value) && (
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={t('Retirer la suite {n}', { n })}
                  onClick={() => onChange(removeSuite(value, index))}><Icon name="close" size={14} /></button>
        )}
      </div>
    </div>
  )
}

function ThreadSuites({ value, onChange, limits, busy }: Pick<Props, 'value' | 'onChange' | 'limits' | 'busy'>) {
  return (
    <fieldset className="col" style={{ gap: 12 }}>
      <legend className="sr-only">{t('Suites du fil')}</legend>
      {value.suites.map((_, i) => (
        <SuiteRow key={i} index={i} value={value} onChange={onChange} limits={limits} busy={busy} />
      ))}
      {canAddSuite(value, limits)
        ? <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} disabled={busy} onClick={() => onChange(addSuite(value, limits))}>
            <Icon name="plus" size={14} />{t('Ajouter une suite')}
          </button>
        : <span className="field-hint">{t('Pas plus de {max} suites.', { max: limits.thread })}</span>}
    </fieldset>
  )
}

export function ThreadsKindFields({ kind, text, onText, value, onChange, limits, busy, hint }: Props) {
  return (
    <div className="col" style={{ gap: 14 }}>
      <TextLabel kind={kind} text={text} onText={onText} limits={limits} busy={busy} hint={hint} />
      {kind === 'poll' && <PollChoices value={value} onChange={onChange} limits={limits} busy={busy} />}
      {kind === 'long_text' && (
        <label className="field">{t('Texte long')}
          <textarea className="textarea" rows={8} value={value.longText} disabled={busy} onChange={e => onChange({ ...value, longText: e.target.value })}
                    placeholder={t('Le texte long (jusqu’à {max} caractères)', { max: num(limits.longText) })} />
          <Counter text={value.longText} max={limits.longText} />
        </label>
      )}
      {kind === 'thread' && <ThreadSuites value={value} onChange={onChange} limits={limits} busy={busy} />}
    </div>
  )
}
