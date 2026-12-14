// Webhook d'une automatisation à déclencheur « webhook reçu » : création, adresse, jeton et secret montrés une seule
// fois, interrupteur, mode, régénération et journal des appels (docs/CM_CHAIN_HOOKS.md).
import { useEffect, useRef, useState, type RefObject } from 'react'
import {
  createRuleHook, deleteRuleHook, getRuleHook, getRuleHookCalls, rotateRuleHook, updateRuleHook,
} from '../api'
import type { Catalog, Rule } from '../../../core/apps/chain/rules/chain.ts'
import { hookVariables } from '../../../core/apps/chain/rules/chain-form.ts'
import type { Hook, HookCall, HookMode } from '../../../core/apps/chain/rules/chain-hooks.ts'
import { confirmDialog } from '../../../ui/confirm'
import { SENSITIVE_ATTRS } from '../../../lib/analytics'
import { Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { fmtDayTime, num } from '../../../lib/format'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import RunDetail from './RunDetail'
import { TONE_COLOR } from './journal-logic'
import {
  HOOK_MODES, MODE_TEXT, appendCalls, callView, closeShown, copyView, hasMoreCalls, nextCallsBefore, refusedText, splitSecrets,
  type CopyState, type Shown,
} from './hooks-logic'

const loadHook = (id: number) => getRuleHook(id)
  .then(async hook => {
    const calls = hook ? await getRuleHookCalls(id) : []
    return { hook, calls, more: hasMoreCalls(calls) }
  })
const RUN_LINK = { padding: 0, font: 'inherit', color: 'var(--accent)', textDecoration: 'underline', cursor: 'pointer' } as const
const modeOptions = (): [HookMode, string][] => HOOK_MODES.map(m => [m, t(MODE_TEXT[m].label)])

function CopyField({ label, value }: { label: string; value: string }) {
  const [state, setState] = useState<CopyState>('idle')
  const view = copyView(state, label, t)
  const copy = () => {
    const done = navigator.clipboard?.writeText(value)
    if (!done) { setState('failed'); return }
    done.then(() => setState('copied'), () => setState('failed'))
  }
  return (
    <div className="col" style={{ gap: 4, minWidth: 0 }}>
      <span className="tiny muted">{label}</span>
      <div className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
        <code className="grow" style={{ overflowWrap: 'anywhere', minWidth: 0 }}>{value}</code>
        <button type="button" className="btn btn-sm" aria-label={view.ariaLabel} onClick={copy}>
          <Icon name={state === 'copied' ? 'check' : 'link'} size={14} />{view.text}
        </button>
      </div>
      <span className="field-err" aria-live="polite">{view.error}</span>
    </div>
  )
}

function ShownOnce({ shown, onClose }: { shown: NonNullable<Shown>; onClose: () => void }) {
  const title = useRef<HTMLSpanElement>(null)
  useEffect(() => { title.current?.focus() }, [])
  return (
    <div {...SENSITIVE_ATTRS} className={`card col ${SENSITIVE_ATTRS.className}`} style={{ gap: 10, borderLeft: '4px solid var(--warn)' }}>
      <span ref={title} tabIndex={-1} className="strong small">{t('Copiez-les maintenant : ils ne seront plus affichés.')}</span>
      <span className="tiny muted">{t('Perdus ? « Régénérer » en donne de nouveaux, et les anciens cessent de marcher.')}</span>
      <CopyField label={t('Jeton (mode Jeton)')} value={shown.token} />
      <CopyField label={t('Adresse avec le jeton (Stream Deck), en POST seulement')} value={shown.streamDeckUrl} />
      <CopyField label={t('Secret de signature (mode Signature)')} value={shown.secret} />
      <div><button type="button" className="btn btn-sm btn-primary" onClick={onClose}>{t('Je les ai notés')}</button></div>
    </div>
  )
}

function CallList({ ruleId, calls, more, catalog, refreshing, onMore, onRefresh }: {
  ruleId: number; calls: HookCall[]; more: boolean; catalog: Catalog; refreshing: boolean
  onMore: (page: HookCall[]) => void; onRefresh: () => void
}) {
  const [open, setOpen] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const loadMore = () => {
    setLoading(true)
    setErr('')
    getRuleHookCalls(ruleId, nextCallsBefore(calls))
      .then(onMore)
      .catch(e => setErr(e?.message || t('Erreur')))
      .finally(() => setLoading(false))
  }
  const refresh = (
    <div><button type="button" className="btn btn-sm" disabled={refreshing} onClick={() => { setErr(''); onRefresh() }}>
      <Icon name="refresh" size={14} />{t('Actualiser')}
    </button></div>
  )
  if (calls.length === 0) return <div className="col" style={{ gap: 8 }}><span className="small muted">{t('Aucun appel reçu pour l’instant.')}</span>{refresh}</div>
  return (
    <div className="col" style={{ gap: 8 }}>
      {refresh}
      <ul className="list col" style={{ gap: 6 }}>
        {calls.map(c => {
          const v = callView(c, t, fmtDayTime, num)
          return (
            <li key={v.id} className="col" style={{ gap: 4, alignItems: 'stretch', padding: '6px 0 6px 10px', borderLeft: `3px solid ${TONE_COLOR[v.tone]}` }}>
              <span className="row-nw small" style={{ gap: 8, flexWrap: 'wrap' }}>
                <span>{v.at}</span>
                <span style={{ color: TONE_COLOR[v.tone] }}>{v.status}</span>
                <span className="muted">{v.size}</span>
                {v.runId !== null && v.run && (
                  <button type="button" className="btn-ghost small" style={RUN_LINK} aria-expanded={open === v.runId}
                          onClick={() => setOpen(open === v.runId ? null : v.runId)}>{v.run}</button>
                )}
              </span>
              {v.runId !== null && open === v.runId && <RunDetail runId={v.runId} catalog={catalog} />}
            </li>
          )
        })}
      </ul>
      {err && <Msg kind="err">{err}</Msg>}
      {more && <div><button type="button" className="btn btn-sm" disabled={loading} onClick={loadMore}>{t('Voir plus')}</button></div>}
    </div>
  )
}

function CreateHook({ busy, onCreate }: { busy: boolean; onCreate: (mode: HookMode) => void }) {
  const [mode, setMode] = useState<HookMode>('token')
  return (
    <div className="col" style={{ gap: 8 }}>
      <span className="small">{t('Une adresse secrète qu’une autre application appelle en POST pour lancer cette automatisation.')}</span>
      <Seg value={mode} options={modeOptions()} onChange={setMode} label={t('Mode du webhook')} />
      <span className="tiny muted">{t(MODE_TEXT[mode].help)}</span>
      <div>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => onCreate(mode)}>
          <Icon name="plus" size={16} />{t('Créer le webhook')}
        </button>
      </div>
    </div>
  )
}

function HookSettings({ hook, busy, rotateRef, onPatch, onRotate, onDelete }: {
  hook: Hook; busy: boolean; rotateRef: RefObject<HTMLButtonElement>
  onPatch: (body: { enabled?: boolean; mode?: HookMode }) => void; onRotate: () => void; onDelete: () => void
}) {
  return (
    <div className="col" style={{ gap: 10 }}>
      <CopyField label={t('Adresse (POST)')} value={hook.url} />
      <label className="row-nw small" style={{ gap: 8, alignItems: 'center' }}>
        <input type="checkbox" role="switch" className="nt-switch" checked={hook.enabled} disabled={busy}
               onChange={e => onPatch({ enabled: e.target.checked })} />
        {hook.enabled ? t('Webhook actif') : t('Webhook coupé : les appels sont refusés')}
      </label>
      <Seg value={hook.mode} options={modeOptions()} onChange={mode => !busy && mode !== hook.mode && onPatch({ mode })} label={t('Mode du webhook')} />
      <span className="tiny muted">{t(MODE_TEXT[hook.mode].help)}</span>
      {hook.last_called_at && <span className="tiny muted">{t('Dernier appel {at}', { at: fmtDayTime(hook.last_called_at) })}</span>}
      <div className="row" style={{ gap: 8 }}>
        <button ref={rotateRef} type="button" className="btn btn-sm" disabled={busy} onClick={onRotate}><Icon name="refresh" size={16} />{t('Régénérer')}</button>
        <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={onDelete}><Icon name="trash" size={16} />{t('Supprimer le webhook')}</button>
      </div>
    </div>
  )
}

export default function HookPanel({ rule, catalog }: { rule: Rule; catalog: Catalog }) {
  const id = rule.id
  const { data, error, loading, setData, reload } = useLoad(() => loadHook(id), [id])
  const rotateRef = useRef<HTMLButtonElement>(null)
  const [shown, setShown] = useState<Shown>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const vars = hookVariables(rule.definition.trigger).map(v => v.name.slice('hook.'.length))
  const refused = refusedText(rule)

  const act = <T,>(run: () => Promise<T>, done: (res: T) => void) => {
    setBusy(true)
    setErr('')
    run().then(done)
      .catch(e => { setErr(e?.message || t('Erreur')); if (e?.status === 409) reload() })
      .finally(() => setBusy(false))
  }
  const withSecrets = (res: Parameters<typeof splitSecrets>[0]) => {
    const { hook, shown: next } = splitSecrets(res)
    setData(d => (d ? { ...d, hook } : d))
    setShown(next)
  }
  const rotate = async () => {
    if (!await confirmDialog({ message: t('Régénérer le jeton et le secret ? Les anciens cessent de marcher tout de suite.'), confirmLabel: t('Régénérer') })) return
    act(() => rotateRuleHook(id), withSecrets)
  }
  const remove = async () => {
    if (!await confirmDialog({ message: t('Supprimer le webhook et son journal ? L’adresse cessera de marcher.'), confirmLabel: t('Supprimer'), danger: true })) return
    act(() => deleteRuleHook(id), () => { setShown(closeShown()); setData(d => (d ? { hook: null, calls: [], more: false } : d)) })
  }

  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="chain-hook">
      <h2 id="chain-hook" style={{ margin: 0, fontSize: 16 }}>{t('Webhook')}</h2>
      {refused && <span className="tiny muted">{t(refused)}</span>}
      {vars.length > 0 && <span className="tiny muted">{t('Corps JSON accepté : {names}', { names: vars.join(', ') })}</span>}
      {err && <Msg kind="err">{err}</Msg>}
      {error && <Msg kind="err">{error}</Msg>}
      {!data && !error && <Skeleton h={60} />}
      {shown && <ShownOnce key={shown.token} shown={shown} onClose={() => { setShown(closeShown()); rotateRef.current?.focus() }} />}
      {data && !data.hook && <CreateHook busy={busy} onCreate={mode => act(() => createRuleHook(id, mode), withSecrets)} />}
      {data?.hook && (
        <>
          <HookSettings hook={data.hook} busy={busy} rotateRef={rotateRef} onRotate={rotate} onDelete={remove}
                        onPatch={body => act(() => updateRuleHook(id, body), hook => setData(d => (d ? { ...d, hook } : d)))} />
          <h3 style={{ margin: 0, fontSize: 14 }}>{t('Appels reçus')}</h3>
          <CallList ruleId={id} calls={data.calls} more={data.more} catalog={catalog} refreshing={loading} onRefresh={reload}
                    onMore={page => setData(d => (d ? { ...d, calls: appendCalls(d.calls, page), more: hasMoreCalls(page) } : d))} />
        </>
      )}
    </section>
  )
}
