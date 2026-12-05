// Un bloc de l'éditeur : sa brique, sa phrase et un champ par paramètre de son schéma ; un type inconnu devient un
// champ JSON.
import { useId, useState, type ReactNode } from 'react'
import { blockSentence, isToFill, type Block } from '../../core/chain.ts'
import {
  DURATION_UNITS, blockVariables, fieldsOf, isVariable, jsonText, parseJson, splitDuration, type Field, type Path, type Variable,
} from '../../core/chain-form.ts'
import { Icon } from '../../components/ui'
import { t } from '../../i18n'
import {
  apiPath, brickOf, fieldKey, fromLocalInput, localInput, moveNode, nodeAt, optionValue, parseScalar, removeNode, serverAt,
  setParams, withVariable, type EditorState,
} from './editor-logic'
import VariableMenu from './VariableMenu'

const DEFAULT_UNIT = 3600
const SMALL = { minHeight: 40, padding: '6px 12px', fontSize: 15 }

interface ControlProps {
  id: string; field: Field; value: unknown; invalid: boolean; describedBy: string | undefined; onChange: (v: unknown) => void
}

function JsonControl({ id, value, invalid, describedBy, onChange }: ControlProps) {
  const [text, setText] = useState(() => jsonText(value))
  const [bad, setBad] = useState(false)
  return (
    <>
      <textarea id={id} className="textarea" rows={3} value={text} aria-invalid={invalid || bad} aria-describedby={describedBy}
                style={{ fontFamily: 'monospace', fontSize: 13 }}
                onChange={e => {
                  setText(e.target.value)
                  const r = parseJson(e.target.value)
                  setBad('error' in r)
                  if ('value' in r) onChange(r.value)
                }} />
      {bad && <span className="field-err">{t('JSON invalide.')}</span>}
    </>
  )
}

function DurationControl({ id, value, invalid, describedBy, onChange }: ControlProps) {
  const seconds = typeof value === 'number' ? value : null
  const [unit, setUnit] = useState(() => (seconds === null ? DEFAULT_UNIT : splitDuration(seconds).unit))
  return (
    <div className="row-nw" style={{ gap: 8 }}>
      <input id={id} className="input" type="number" min={0} style={SMALL} aria-invalid={invalid} aria-describedby={describedBy}
             value={seconds === null ? '' : seconds / unit}
             onChange={e => onChange(e.target.value === '' ? undefined : Math.round(Number(e.target.value) * unit))} />
      <select className="select" style={{ ...SMALL, width: 'auto' }} value={unit} aria-label={t('Unité')}
              onChange={e => { const next = Number(e.target.value); setUnit(next); if (seconds !== null) onChange(Math.round((seconds / unit) * next)) }}>
        {DURATION_UNITS.map(u => <option key={u.seconds} value={u.seconds}>{t(u.label)}</option>)}
      </select>
    </div>
  )
}

function ManyControl({ field, value, describedBy, onChange }: ControlProps) {
  const chosen = Array.isArray(value) ? value : []
  return (
    <div role="group" className="row" style={{ gap: '4px 14px' }} aria-describedby={describedBy}>
      {field.options.map(o => (
        <label key={String(o.value)} className="row-nw" style={{ gap: 6, fontWeight: 400 }}>
          <input type="checkbox" checked={chosen.includes(o.value)}
                 onChange={e => onChange(e.target.checked ? [...chosen, o.value] : chosen.filter(v => v !== o.value))} />
          {o.label}
        </label>
      ))}
    </div>
  )
}

function Control(p: ControlProps) {
  const { id, field, value, invalid, describedBy, onChange } = p
  const common = { id, className: 'input', style: SMALL, 'aria-invalid': invalid, 'aria-describedby': describedBy }
  if (field.kind === 'json') return <JsonControl {...p} />
  if (isVariable(value) && field.kind !== 'text') {
    return (
      <span className="row-nw" style={{ gap: 8 }}>
        <code>{value}</code>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange(undefined)}>{t('Retirer la variable')}</button>
      </span>
    )
  }
  if (field.kind === 'boolean') {
    return <input id={id} type="checkbox" checked={value === true} aria-invalid={invalid} aria-describedby={describedBy}
                  onChange={e => onChange(e.target.checked)} />
  }
  if (field.kind === 'duration') return <DurationControl {...p} />
  if (field.kind === 'date') return <input {...common} type="datetime-local" value={localInput(value)} onChange={e => onChange(fromLocalInput(e.target.value))} />
  if (field.kind === 'list') {
    return <textarea {...common} className="textarea" rows={3} placeholder={t('Une valeur par ligne')}
                     value={Array.isArray(value) ? value.join('\n') : ''}
                     onChange={e => onChange(e.target.value.split('\n').map(l => parseScalar(field.itemKind, l)).filter(v => v !== undefined))} />
  }
  if ((field.kind === 'enum' || field.kind === 'choice') && field.options.length) {
    if (field.multiple) return <ManyControl {...p} />
    return (
      <select {...common} className="select" value={value === undefined || value === null ? '' : String(value)}
              onChange={e => onChange(optionValue(field.options, e.target.value))}>
        <option value="">{t('Choisir…')}</option>
        {field.options.map(o => <option key={String(o.value)} value={String(o.value)}>{o.label}</option>)}
      </select>
    )
  }
  if (field.kind === 'number' || field.kind === 'integer') {
    return <input {...common} type="number" step={field.kind === 'integer' ? 1 : 'any'} min={field.min} max={field.max}
                  value={typeof value === 'number' ? value : ''} onChange={e => onChange(parseScalar(field.kind, e.target.value))} />
  }
  const kind = field.kind === 'choice' ? 'number' : 'text'
  return <input {...common} type="text" maxLength={field.maxLength} value={typeof value === 'string' || typeof value === 'number' ? value : ''}
                onChange={e => onChange(kind === 'number' ? parseScalar(kind, e.target.value) : e.target.value || undefined)} />
}

function FieldInput({ brickKey, field, value, vars, error, onChange }: {
  brickKey: string; field: Field; value: unknown; vars: readonly Variable[]; error: string | null; onChange: (v: unknown) => void
}) {
  const id = useId()
  const errorId = `${id}-error`
  const shown = isToFill(value) ? undefined : value
  return (
    <div className="field">
      <div className="field-row">
        <label htmlFor={id}>
          {field.required ? t('{label} (obligatoire)', { label: field.label }) : field.label}
          {field.toFill && <> <span className="chip-soft">{t('À compléter')}</span></>}
        </label>
        <VariableMenu field={field} vars={vars} at={{ key: brickKey, value: shown }} onPick={name => onChange(withVariable(field, shown, name))} />
      </div>
      <Control id={id} field={field} value={shown} invalid={!!error} describedBy={error ? errorId : undefined} onChange={onChange} />
      {error && <span id={errorId} className="field-err">{error}</span>}
    </div>
  )
}

/** Monter, descendre (dans une liste) et retirer le bloc. */
function BlockActions({ ed, path }: { ed: EditorState; path: Path }) {
  const inList = typeof path.at(-1) === 'number'
  const btn = 'btn btn-ghost btn-sm'
  return (
    <span className="row-nw" style={{ gap: 2 }}>
      {inList && <button type="button" className={btn} aria-label={t('Monter')} onClick={() => ed.change(moveNode(ed.def, path, -1), true)}><Icon name="up" size={16} /></button>}
      {inList && <button type="button" className={btn} aria-label={t('Descendre')} onClick={() => ed.change(moveNode(ed.def, path, 1), true)}><Icon name="down" size={16} /></button>}
      <button type="button" className={`${btn} btn-danger`} onClick={() => ed.change(removeNode(ed.def, path), true)}>{t('Retirer')}</button>
    </span>
  )
}

export default function SchemaForm({ ed, path, actions, children }: { ed: EditorState; path: Path; actions?: ReactNode; children?: ReactNode }) {
  const block = nodeAt(ed.def, path) as Block
  const brick = brickOf(ed.catalog, block.key)
  const params = block.params ?? {}
  const vars = blockVariables(ed.def, ed.catalog, path)
  const blockError = serverAt(ed.server, apiPath(path))
  const set = (name: string, value: unknown) => {
    const next = value === undefined
      ? Object.fromEntries(Object.entries(params).filter(([k]) => k !== name))
      : { ...params, [name]: value }
    ed.change(setParams(ed.def, path, next))
  }
  return (
    <div className="col" style={{ gap: 10, padding: 14, border: '1px solid var(--border)', borderRadius: 14 }}>
      <div className="row-nw" style={{ gap: 8, alignItems: 'flex-start' }}>
        <div className="col grow" style={{ gap: 2 }}>
          <span className="strong">{brick?.label ?? block.key}</span>
          <span className="small muted">{blockSentence(block, ed.catalog, t)}</span>
        </div>
        {actions}
        <BlockActions ed={ed} path={path} />
      </div>
      {!brick && <span className="field-err">{t('Brique indisponible ou coupée : retirez ce bloc.')}</span>}
      {blockError && <span className="field-err">{blockError}</span>}
      {brick && fieldsOf(brick.params, params, ed.catalog.choices).map(f => {
        const key = fieldKey(path, f.name)
        return <FieldInput key={f.name} brickKey={block.key} field={f} value={params[f.name]} vars={vars} error={serverAt(ed.server, key) ?? ed.errors[key] ?? null}
                           onChange={v => set(f.name, v)} />
      })}
      {children}
    </div>
  )
}
