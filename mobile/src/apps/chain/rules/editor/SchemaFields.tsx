// Champs d'un bloc générés par le schéma de sa brique (core/apps/chain/rules/chain-form.ts) et carte d'un bloc. Un type inconnu du
// formulaire commun arrive ici en champ JSON.
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { View } from 'react-native'
import { t } from '../../../../lib/i18n'
import { Button, Card, Chip, Field as Input, IconButton, Row, Seg, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { Pill, SwitchRow } from '../../../../ui/pill'
import { blockSentence, isToFill, type Block, type BrickKind, type Catalog, type Definition } from '../../../../core/apps/chain/rules/chain.ts'
import {
  DURATION_UNITS, blockVariables, compatibleVars, fieldErrorText, fieldsOf, isVariable, jsonText, parseJson, splitDuration,
  type Field, type FieldError, type Path, type Variable,
} from '../../../../core/apps/chain/rules/chain-form.ts'
import { numberInput, pathKey, withVariable } from '../../../../core/apps/chain/rules/chain-editor.ts'
import { dateInput, dateText, listInput, listText, toggleChoice } from './editor-logic.ts'

export interface EditorApi {
  catalog: Catalog
  definition: Definition
  /** Change à chaque retrait ou déplacement : les listes se redessinent avec leurs saisies relues. */
  gen: number
  errors: Record<string, FieldError[]>
  apiError: { block: string; field: string | null; message: string } | null
  setParam: (path: Path, name: string, value: unknown) => void
  append: (listPath: Path, value: unknown) => void
  remove: (path: Path) => void
  move: (path: Path, delta: number) => void
  toggleNot: (path: Path) => void
  switchGroup: (path: Path) => void
  pick: (kind: BrickKind, onPick: (block: Block) => void) => void
  chooseVariable: (vars: Variable[], onPick: (name: string) => void) => void
}

export const EditorContext = createContext<EditorApi | null>(null)
export function useEditor(): EditorApi {
  const api = useContext(EditorContext)
  if (!api) throw new Error('EditorContext')
  return api
}

/** Saisie libre dont le texte reste celui tapé tant que la valeur ne change pas d'ailleurs (variable, autre bloc). */
function TextBox({ label, value, format, parse, onChange, error, hint, multiline, keyboardType, placeholder }: {
  label: string
  value: unknown
  format: (v: unknown) => string
  parse: (s: string) => { value: unknown } | { error: string }
  onChange: (v: unknown) => void
  error?: string | null
  hint?: string
  multiline?: boolean
  keyboardType?: 'numeric' | 'default'
  placeholder?: string
}) {
  const [raw, setRaw] = useState(() => format(value))
  const [local, setLocal] = useState<string | null>(null)
  const last = useRef(value)
  useEffect(() => {
    if (value !== last.current) { last.current = value; setRaw(format(value)); setLocal(null) }
  }, [value]) // eslint-disable-line react-hooks/exhaustive-deps -- format recréé à chaque rendu : le texte saisi ne se réécrit que quand la valeur reçue change
  const edit = (s: string) => {
    setRaw(s)
    const r = parse(s)
    if ('error' in r) { setLocal(r.error); return }
    setLocal(null)
    last.current = r.value
    onChange(r.value)
  }
  return (
    <Input label={label} value={raw} onChangeText={edit} error={local ?? error} hint={hint} multiline={multiline}
      keyboardType={keyboardType} placeholder={placeholder} autoCapitalize="none" autoCorrect={false} />
  )
}

const shown = (v: unknown) => (v === undefined || v === null || isToFill(v) ? undefined : v)
const asText = (v: unknown) => (typeof shown(v) === 'string' ? v as string : shown(v) === undefined ? '' : String(v))

function DurationBox({ label, value, onChange, error }: { label: string; value: unknown; onChange: (v: unknown) => void; error?: string | null }) {
  const seconds = typeof value === 'number' ? value : null
  const [unit, setUnit] = useState(() => (seconds !== null ? splitDuration(seconds).unit : 3600))
  const set = (n: unknown, u: number) => onChange(typeof n === 'number' ? Math.round(n * u) : n)
  return (
    <View style={{ gap: 6 }}>
      <TextBox label={label} value={value} keyboardType="numeric" error={error}
        format={v => (typeof v === 'number' ? String(v / unit) : asText(v))}
        parse={s => ({ value: numberInput(s) })} onChange={n => set(n, unit)} />
      <Seg label={t('Unité')} value={unit} options={DURATION_UNITS.map(u => [u.seconds, t(u.label)] as [number, string])}
        onChange={u => { setUnit(u); if (seconds !== null) onChange(Math.round((seconds / unit) * u)) }} />
    </View>
  )
}

function FieldInput({ field, value, onChange, error }: { field: Field; value: unknown; onChange: (v: unknown) => void; error?: string | null }) {
  const { c } = useTheme()
  const label = field.required ? t('{label} (obligatoire)', { label: field.label }) : field.label
  const placeholder = field.toFill ? t('À compléter') : undefined
  if (isVariable(value) && field.kind !== 'text') {
    return (
      <View style={{ gap: 6 }}>
        <Txt small bold>{label}</Txt>
        <Row><Chip label={value} selected icon="close" onPress={() => onChange(undefined)} /></Row>
        {error ? <Txt small color={c.danger}>{error}</Txt> : null}
      </View>
    )
  }
  switch (field.kind) {
    case 'text':
      return <TextBox label={label} value={value} error={error} placeholder={placeholder} multiline={(field.maxLength ?? 0) > 120}
        format={asText} parse={s => ({ value: s === '' ? undefined : s })} onChange={onChange} />
    case 'number':
    case 'integer':
      return <TextBox label={label} value={value} error={error} placeholder={placeholder} keyboardType="numeric"
        format={asText} parse={s => ({ value: numberInput(s) })} onChange={onChange} />
    case 'boolean':
      return (
        <View>
          <SwitchRow label={label} value={value === true} onChange={onChange} />
          {error ? <Txt small color={c.danger}>{error}</Txt> : null}
        </View>
      )
    case 'date':
      return <TextBox label={label} value={value} error={error} placeholder={placeholder} hint={t('Exemple : 2026-12-31 18:00')}
        format={v => dateText(shown(v))} parse={s => ({ value: dateInput(s) })} onChange={onChange} />
    case 'duration':
      return <DurationBox label={label} value={shown(value)} onChange={onChange} error={error} />
    case 'list':
      return <TextBox label={label} value={value} error={error} placeholder={placeholder} multiline hint={t('Une valeur par ligne')}
        format={v => listText(shown(v))} parse={s => ({ value: listInput(s, field.itemKind) })} onChange={onChange} />
    case 'enum':
    case 'choice':
      if (!field.options.length) {
        return <TextBox label={label} value={value} error={error} placeholder={placeholder}
          format={asText} parse={s => ({ value: numberInput(s) })} onChange={onChange} />
      }
      return (
        <View style={{ gap: 6 }}>
          <Txt small bold>{label}</Txt>
          <Row wrap>
            {field.options.map(o => {
              const on = field.multiple ? Array.isArray(value) && value.includes(o.value) : value === o.value
              return <Chip key={String(o.value)} label={o.label} selected={on} onPress={() => onChange(toggleChoice(value, o.value, field.multiple))} />
            })}
          </Row>
          {field.toFill ? <Txt small color={c.warn}>{t('À compléter')}</Txt> : null}
          {error ? <Txt small color={c.danger}>{error}</Txt> : null}
        </View>
      )
    default:
      return <TextBox label={label} value={value} error={error} multiline hint={t('Valeur JSON')}
        format={v => jsonText(shown(v))} parse={s => { const r = parseJson(s); return 'error' in r ? { error: t('JSON invalide.') } : r }}
        onChange={onChange} />
  }
}

/** Champs du bloc à `path`, avec le choix d'une variable compatible quand il y en a. */
export function SchemaFields({ path, block }: { path: Path; block: Block }) {
  const ed = useEditor()
  const brick = ed.catalog.bricks.find(b => b.key === block.key)
  if (!brick) return null
  const params = block.params ?? {}
  const key = pathKey(path)
  const vars = blockVariables(ed.definition, ed.catalog, path)
  const fields = fieldsOf(brick.params, params, ed.catalog.choices)
  if (!fields.length) return null
  return (
    <View style={{ gap: space.md }}>
      {fields.map(field => {
        const err = ed.errors[key]?.find(e => e.name === field.name)
        const api = ed.apiError?.block === key && ed.apiError.field === field.name ? ed.apiError.message : null
        const set = (v: unknown) => ed.setParam(path, field.name, v)
        const usable = compatibleVars(field, vars, { key: block.key, value: params[field.name] })
        return (
          <View key={field.name} style={{ gap: 4 }}>
            <FieldInput field={field} value={params[field.name]} onChange={set} error={api ?? (err ? fieldErrorText(err, t) : null)} />
            {usable.length ? (
              <Button small kind="ghost" icon="link" title={t('Insérer une variable')} style={{ alignSelf: 'flex-start' }}
                onPress={() => ed.chooseVariable(usable, name => set(withVariable(field, params[field.name], name)))} />
            ) : null}
          </View>
        )
      })}
    </View>
  )
}

/** Carte d'un bloc : nom de la brique, phrase, champs, actions et sous-listes (`children`). */
export function BlockCard({ path, block, actions, children, negated }: {
  path: Path
  block: Block
  actions?: ReactNode
  children?: ReactNode
  negated?: boolean
}) {
  const { c } = useTheme()
  const ed = useEditor()
  const brick = ed.catalog.bricks.find(b => b.key === block.key)
  const key = pathKey(path)
  const err = ed.apiError?.block === key ? ed.apiError : null
  const onField = !!err?.field && !!brick && fieldsOf(brick.params, block.params ?? {}, ed.catalog.choices).some(f => f.name === err.field)
  const blockError = err && !onField ? err.message : null
  return (
    <Card style={{ gap: space.md }}>
      <Row gap={space.sm}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Row gap={space.xs} wrap>
            {negated ? <Pill tone="warn">{t('Inversée')}</Pill> : null}
            <Txt bold>{brick ? brick.label : t('brique indisponible ({key})', { key: block.key })}</Txt>
          </Row>
          {brick ? <Txt small muted>{blockSentence(block, ed.catalog, t)}</Txt> : null}
        </View>
        <IconButton icon="trash" label={t('Retirer')} color={c.danger} onPress={() => ed.remove(path)} />
      </Row>
      {blockError ? <Txt small color={c.danger}>{blockError}</Txt> : null}
      <SchemaFields path={path} block={block} />
      {actions ? <Row wrap>{actions}</Row> : null}
      {children}
    </Card>
  )
}
