// Éditeur d'une automatisation généré par le catalogue : Quand / Et si / Alors faire. Nouvelle (vide ou pré-remplie
// par un modèle) ou enregistrée (`id`) ; rien n'est envoyé avant « Enregistrer ». Une automatisation active doit
// rester complète : mêmes contrôles que l'API, dont l'erreur 422 s'affiche sous le champ visé.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { View } from 'react-native'
import { createChainRule, getChainCatalog, getChainRule, updateChainRule } from '../../api'
import type { ApiError } from '../../../../lib/http'
import { t } from '../../../../lib/i18n'
import { Button, Field, H2, Msg, Screen, Skeleton, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { missingBricks, type Block, type BrickKind, type Catalog, type Rule } from '../../../../core/apps/chain/rules/chain.ts'
import { blockPaths, definitionToSend, type Path, type Variable } from '../../../../core/apps/chain/rules/chain-form.ts'
import { BlockPickerSheet } from './BlockPickerSheet'
import { ConditionTree } from './ConditionTree'
import { appendAt, blockFor, checkDraft, draftOk, emptyDefinition, locateApiError, moveAt, pathKey, removeAt, ruleDraft, setParamAt, switchGroup, templateDraft, toggleNot, type Draft } from '../../../../core/apps/chain/rules/chain-editor.ts'
import { BlockCard, EditorContext, type EditorApi } from './SchemaFields'
import { StepList } from './StepList'
import { TrialSheet } from './TrialSheet'
import { VariableSheet } from './VariableSheet'

type ApiErr = { block: string; field: string | null; message: string }

function Section({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <View style={{ gap: space.sm }}>
      <H2>{title}</H2>
      <Txt small muted>{hint}</Txt>
      {children}
    </View>
  )
}

export function EditorScreen({ id, modele }: { id: number | null; modele?: string }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [saved, setSaved] = useState<Rule | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [base, setBase] = useState('')
  const [loadErr, setLoadErr] = useState('')
  const [notFound, setNotFound] = useState(false)
  const [gen, setGen] = useState(0)
  const [checked, setChecked] = useState(false)
  const [apiErr, setApiErr] = useState<ApiErr | null>(null)
  const [notice, setNotice] = useState('')
  const [picker, setPicker] = useState<{ kind: BrickKind; onPick: (b: Block) => void } | null>(null)
  const [vars, setVars] = useState<{ list: Variable[]; onPick: (name: string) => void } | null>(null)
  const [trialOpen, setTrialOpen] = useState(false)
  const seq = useRef(0)

  const load = useCallback(() => {
    const n = ++seq.current
    return Promise.all([getChainCatalog(), id ? getChainRule(id) : Promise.resolve(null)])
      .then(([cat, rule]) => {
        if (n !== seq.current) return
        const d = rule ? ruleDraft(rule) : modele ? templateDraft(cat, modele) : { title: '', definition: emptyDefinition() }
        setCatalog(cat)
        setSaved(rule)
        setNotFound(!d)
        setDraft(d ?? { title: '', definition: emptyDefinition() })
        setBase(rule && d ? JSON.stringify(d) : '')
        setLoadErr('')
      })
      .catch((e: Error) => { if (n === seq.current) setLoadErr(e?.message || t('Chargement impossible')) })
  }, [id, modele])
  useEffect(() => { load() }, [load])

  const edit = (fn: (d: Draft) => Draft, structural = false) => {
    setDraft(d => (d ? fn(d) : d))
    setNotice('')
    setApiErr(null)
    if (structural) setGen(g => g + 1)
  }
  const onDef = (fn: (def: Draft['definition']) => Draft['definition'], structural = false) =>
    edit(d => ({ ...d, definition: fn(d.definition) }), structural)

  const check = useMemo(() => (draft && catalog ? checkDraft(draft, catalog, saved?.enabled ?? false) : null), [draft, catalog, saved])
  const dirty = !!draft && JSON.stringify(draft) !== base

  const api: EditorApi | null = catalog && draft ? {
    catalog, definition: draft.definition, gen, apiError: apiErr,
    errors: checked && check ? check.fields : {},
    setParam: (path: Path, name: string, value: unknown) => onDef(def => setParamAt(def, catalog, path, name, value)),
    append: (path: Path, value: unknown) => onDef(def => appendAt(def, path, value), true),
    remove: (path: Path) => onDef(def => removeAt(def, path), true),
    move: (path: Path, delta: number) => onDef(def => moveAt(def, path, delta), true),
    toggleNot: (path: Path) => onDef(def => toggleNot(def, path), true),
    switchGroup: (path: Path) => onDef(def => switchGroup(def, path), true),
    pick: (kind, onPick) => setPicker({ kind, onPick }),
    chooseVariable: (list, onPick) => setVars({ list, onPick }),
  } : null

  const save = async () => {
    if (!draft || !catalog || !check) return
    setChecked(true)
    setNotice('')
    if (!draftOk(check)) { setApiErr(null); return }
    const body = { title: draft.title.trim(), definition: definitionToSend(draft.definition, catalog) }
    try {
      const rule = saved ? await updateChainRule(saved.id, body) : await createChainRule(body)
      const d = ruleDraft(rule)
      setSaved(rule)
      setDraft(d)
      setBase(JSON.stringify(d))
      setGen(g => g + 1)
      setChecked(false)
      setApiErr(null)
      setNotice(t('Automatisation enregistrée.'))
    } catch (e) {
      const err = e as ApiError
      const at = locateApiError(err.data?.path)
      setApiErr({ block: at?.block ?? '', field: at?.field ?? null, message: err.message || t('Erreur') })
    }
  }

  if (loadErr) return <Screen><Msg kind="err">{loadErr}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={() => { setLoadErr(''); load() }} /></Screen>
  if (!api || !draft || !catalog || !check) return <Screen><Skeleton h={120} n={3} /></Screen>

  const def = draft.definition
  const missing = missingBricks(def, catalog)
  const inBlock = !!apiErr && blockPaths(def).some(e => pathKey(e.path) === apiErr.block)
  const titleErr = apiErr?.block === 'title' ? apiErr.message : null
  const topErr = apiErr && !inBlock && !titleErr ? apiErr.message : null
  const problems = checked ? [
    check.trigger ? t('Choisissez un déclencheur avant d’activer.') : null,
    check.steps ? t('Ajoutez au moins une action avant d’activer.') : null,
    Object.keys(check.fields).length ? t('Corrigez les champs signalés.') : null,
  ].filter((x): x is string => !!x) : []

  return (
    <EditorContext.Provider value={api}>
      <Screen>
        {notFound ? <Msg kind="warn">{t('Modèle introuvable : automatisation vide.')}</Msg> : null}
        {missing.length ? <Msg kind="warn">{t('Briques indisponibles : {list}', { list: missing.join(', ') })}</Msg> : null}
        {saved?.enabled ? <Msg kind="info">{t('Automatisation active : chaque champ doit être complété.')}</Msg> : null}
        <Field label={t('Titre')} value={draft.title} maxLength={200} onChangeText={s => edit(d => ({ ...d, title: s }))}
          error={titleErr ?? (checked && check.title ? t('Titre obligatoire.') : null)} />

        <Section title={t('Quand')} hint={t('Ce qui lance l’automatisation.')}>
          {def.trigger
            ? <BlockCard path={['trigger']} block={def.trigger} />
            : <Button small icon="plus" title={t('Choisir un déclencheur')} style={{ alignSelf: 'flex-start' }}
                onPress={() => api.pick('trigger', block => onDef(d => ({ ...d, trigger: block }), true))} />}
        </Section>

        <Section title={t('Et si')} hint={t('Toutes ces conditions doivent être remplies (facultatif).')}>
          <ConditionTree nodes={def.conditions} />
        </Section>

        <Section title={t('Alors faire')} hint={t('Les actions, dans l’ordre.')}>
          <StepList path={['steps']} steps={def.steps} />
        </Section>

        {problems.map(p => <Msg key={p} kind="err">{p}</Msg>)}
        {topErr ? <Msg kind="err">{topErr}</Msg> : null}
        {notice ? <Msg kind="ok">{notice}</Msg> : null}
        <Button kind="primary" icon="check" title={t('Enregistrer')} disabled={!!saved && !dirty} onPress={save} />
        <Button icon="refresh" title={t('Tester sur 7 jours')} disabled={!saved || dirty} onPress={() => setTrialOpen(true)} />
        {!saved || dirty ? <Txt small muted>{t('Enregistrez pour tester sur 7 jours.')}</Txt> : null}
      </Screen>

      <BlockPickerSheet kind={picker?.kind ?? null} catalog={catalog} onClose={() => setPicker(null)}
        onPick={brick => { picker?.onPick(blockFor(brick)); setPicker(null) }} />
      <VariableSheet vars={vars?.list ?? null} onClose={() => setVars(null)}
        onPick={name => { vars?.onPick(name); setVars(null) }} />
      <TrialSheet rule={trialOpen ? saved : null} onClose={() => setTrialOpen(false)}
        onTried={trial => setSaved(r => (r ? { ...r, last_trial: trial } : r))} />
    </EditorContext.Provider>
  )
}
