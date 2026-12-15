// Éditeur d'une automatisation (/chain/new, /chain/new?modele=<clé>, /chain/:id/edit) : « Quand », « Et si »,
// « Alors faire », chaque bloc dessiné par le schéma de sa brique venu du catalogue.
import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError } from '../../../lib/api'
import { createRule, getChainCatalog, getRule, updateRule } from '../api'
import type { Catalog, Rule } from '../../../core/apps/chain/rules/chain.ts'
import { definitionToSend } from '../../../core/apps/chain/rules/chain-form.ts'
import { Msg, Skeleton } from '../../../ui/ui'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import BlockPicker from './BlockPicker'
import ConditionTree from './ConditionTree'
import SchemaForm from './SchemaForm'
import StepList from './StepList'
import TrialPanel from './TrialPanel'
import { blankDraft, blockFor, brickOf, ruleDraft, sameDraft, setAt, templateDraft, type Draft } from '../../../core/apps/chain/rules/chain-editor.ts'
import { fieldErrors, serverAt, serverError, shownInline, type EditorState, type ServerError } from './editor-logic'
import { ruleIdOf } from './journal-logic'
import { ruleHref } from './rules-logic'

function Section({ title, hint, error, children }: { title: string; hint: string; error: string | null; children: ReactNode }) {
  return (
    <section className="card col" style={{ gap: 12 }}>
      <div>
        <h2 className="section-title">{title}</h2>
        <p className="small muted" style={{ margin: '2px 0 0' }}>{hint}</p>
      </div>
      {error && <span className="field-err">{error}</span>}
      {children}
    </section>
  )
}

function Editor({ catalog, rule: loaded, start, templateMissing }: {
  catalog: Catalog; rule: Rule | null; start: Draft; templateMissing: string[]
}) {
  const navigate = useNavigate()
  const [rule, setRule] = useState(loaded)
  const [saved, setSaved] = useState(start)
  const [draft, setDraft] = useState(start)
  const [tried, setTried] = useState(false)
  const [saving, setSaving] = useState(false)
  const [server, setServer] = useState<ServerError | null>(null)
  const [ok, setOk] = useState('')
  const [gen, setGen] = useState(0)

  const def = draft.definition
  const errors = fieldErrors(def, catalog, t, rule?.enabled ?? false)
  const ed: EditorState = {
    catalog, def, server, gen, errors: tried ? errors : {},
    change: (next, structural = false) => {
      setDraft(d => ({ ...d, definition: next }))
      setOk('')
      if (structural) setGen(g => g + 1)
    },
  }
  const dirty = !rule || !sameDraft(draft, saved)

  const save = () => {
    setTried(true)
    setServer(null)
    setOk('')
    if (!draft.title.trim() || Object.keys(errors).length) return
    setSaving(true)
    const body = { title: draft.title.trim(), definition: definitionToSend(def, catalog) }
    ;(rule ? updateRule(rule.id, body) : createRule(body))
      .then(r => {
        const d = ruleDraft(r)
        setRule(r)
        setDraft(d)
        setSaved(d)
        setTried(false)
        setOk(t('Automatisation enregistrée.'))
        if (!rule) navigate(`/chain/${r.id}/edit`, { replace: true })
      })
      .catch(e => setServer(e instanceof ApiError ? serverError(e.data, e.message) : { path: null, message: e?.message || t('Erreur') }))
      .finally(() => setSaving(false))
  }

  const titleError = serverAt(server, 'title') ?? (tried && !draft.title.trim() ? t('Champ obligatoire.') : null)
  return (
    <>
      {templateMissing.length > 0 && (
        <Msg kind="err">{t('Ce modèle utilise des briques qui vous manquent : {keys}.', { keys: templateMissing.join(', ') })}</Msg>
      )}
      {server && !shownInline(server.path, def) && <Msg kind="err">{server.message}</Msg>}
      <label className="field card">
        {t('Nom de l’automatisation')}
        <input className="input" value={draft.title} maxLength={200} aria-invalid={!!titleError}
               onChange={e => { const title = e.target.value; setDraft(d => ({ ...d, title })) }} />
        {titleError && <span className="field-err">{titleError}</span>}
      </label>
      <Section title={t('Quand')} hint={t('Ce qui lance l’automatisation.')} error={serverAt(server, 'trigger')}>
        {def.trigger
          ? <SchemaForm ed={ed} path={['trigger']} />
          : <BlockPicker catalog={catalog} kind="trigger" label={t('Choisir un déclencheur…')}
                         onPick={key => { const b = brickOf(catalog, key); if (b) ed.change(setAt(def, ['trigger'], blockFor(b))) }} />}
      </Section>
      <Section title={t('Et si')} hint={t('Facultatif : toutes ces conditions doivent être remplies.')} error={null}>
        <ConditionTree ed={ed} listPath={['conditions']} />
      </Section>
      <Section title={t('Alors faire')} hint={t('Les actions, dans l’ordre.')} error={serverAt(server, 'steps')}>
        <StepList ed={ed} listPath={['steps']} />
      </Section>
      <div className="row" style={{ gap: 10 }}>
        <button type="button" className="btn btn-primary" disabled={saving || !dirty} onClick={save}>
          {saving ? t('Enregistrement…') : t('Enregistrer')}
        </button>
        <Link className="btn btn-ghost" to={rule ? ruleHref(rule.id) : '/chain'}>{rule ? t('Voir l’automatisation') : t('Annuler')}</Link>
        {ok && <span className="small" role="status">{ok}</span>}
        {tried && Object.keys(errors).length > 0 && <span className="field-err">{t('Corrigez les champs signalés.')}</span>}
      </div>
      <TrialPanel ruleId={rule?.id ?? null} last={rule?.last_trial ?? null} dirty={dirty}
                  onDone={trial => setRule(r => (r ? { ...r, last_trial: trial } : r))} />
    </>
  )
}

export default function RuleEditorPage() {
  const { id } = useParams()
  const ruleId = id === undefined ? null : ruleIdOf(id)
  if (id !== undefined && ruleId === null) {
    return <div className="col"><h1>{t('Page introuvable')}</h1><Link to="/chain">{t('Chain Maker')}</Link></div>
  }
  return <EditorPage ruleId={ruleId} />
}

function EditorPage({ ruleId }: { ruleId: number | null }) {
  const modele = useSearchParams()[0].get('modele')
  const { data, error, loading } = useLoad(
    () => Promise.all([getChainCatalog(), ruleId === null ? Promise.resolve(null) : getRule(ruleId)])
      .then(([catalog, rule]) => ({ catalog, rule })),
    [ruleId])
  const [ready, setReady] = useState<{ start: Draft; rule: Rule | null } | null>(null)
  if (data && !loading && !ready) {
    setReady({ rule: data.rule, start: data.rule ? ruleDraft(data.rule) : templateDraft(data.catalog, modele) ?? blankDraft() })
  }

  const tpl = !ruleId && modele ? data?.catalog.templates.find(x => x.key === modele) : undefined
  return (
    <>
      <div className="page-head">
        <div>
          <h1 style={{ margin: 0 }}>{ruleId === null ? t('Nouvelle automatisation') : t('Modifier l’automatisation')}</h1>
          {tpl && <p style={{ margin: 0 }}>{t('Modèle : {title}', { title: tpl.title })}</p>}
        </div>
      </div>
      {error && <Msg kind="err">{error}</Msg>}
      {!ready && !error && <Skeleton h={140} n={3} />}
      {data && ready && (
        <div className="col" style={{ gap: 16 }}>
          {modele && !ruleId && !tpl && <Msg>{t('Modèle introuvable : vous partez d’une page blanche.')}</Msg>}
          <Editor catalog={data.catalog} rule={ready.rule} start={ready.start} templateMissing={tpl?.missing.map(m => m.key) ?? []} />
        </div>
      )}
    </>
  )
}
