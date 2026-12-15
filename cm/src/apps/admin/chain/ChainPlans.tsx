// Administration → Chain Maker → Plans (/admin/chain/plans) : créer, modifier et supprimer un plan (briques permises,
// limites, prix indicatif), l'attribuer à une personne ou le lui retirer, et voir la consommation de chaque titulaire
// (docs/CM_CHAIN_PLANS.md). Un plan ferme à son titulaire toutes les briques qu'il ne contient pas, sauf exception
// personnelle « activée » : la page le dit avant d'attribuer.
import { useEffect, useState, type FormEvent } from 'react'
import { ApiError } from '../../../lib/api'
import type { AdminUser } from '../../../lib/admin-public-api'
import {
  assignChainPlan, createChainPlan, deleteChainPlan, getChainBricks, getChainPlans, updateChainPlan,
  type AdminBrick, type AdminPlan, type PlanHolder,
} from './api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { fmtDateTime } from '../../../lib/format'
import { getLang, locale, t } from '../../../lib/i18n'
import { PersonSearch } from './ChainBricks'
import {
  brickGroups, brickLabel, closedBy, groupState, knownCount, limitLabel, planBody, planErrors, planForm, planOf, preview,
  priceText, providerLabel, removedFeatures, unknownFeatures, usageLines, withFeatures, type PlanForm,
} from './chain-logic'
import { Pill, Progress, errorText, useAdmin } from '../shared'

const CLOSED_SHOWN = 6

interface Data { plans: AdminPlan[]; limits: string[]; bricks: AdminBrick[] }

/** Plans et briques : l'éditeur et l'avertissement d'attribution ont besoin du catalogue entier. */
async function readAll(run: ReturnType<typeof useAdmin>): Promise<Data> {
  const [p, b] = await Promise.all([run(getChainPlans), run(getChainBricks)])
  return { plans: p.plans, limits: p.limits, bricks: b.bricks }
}

/** Message d'un refus de l'API, avec la brique ou la limite en cause. */
function refusal(e: unknown): string {
  const key = e instanceof ApiError && typeof e.data?.key === 'string' ? e.data.key : null
  return key ? t('{message} ({key})', { message: errorText(e), key }) : errorText(e)
}

export default function ChainPlans() {
  const run = useAdmin()
  const [data, setData] = useState<Data | null>(null)
  const [err, setErr] = useState('')
  const [edit, setEdit] = useState<AdminPlan | 'new' | null>(null)
  const load = async () => { try { setData(await readAll(run)); setErr('') } catch (e) { setErr(errorText(e)) } }
  useEffect(() => { readAll(run).then(setData).catch(e => setErr(errorText(e))) }, [run])

  return (
    <>
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={160} n={2} />}
      {data && (
        <section className="card card-flush" aria-labelledby="chain-plans-head">
          <h2 id="chain-plans-head" className="adm-cat-head">
            {t('Plans')}<span className="adm-count">{data.plans.length}</span>
            <button type="button" className="btn btn-sm btn-primary" style={{ marginInlineStart: 'auto' }} onClick={() => setEdit('new')}>
              <Icon name="plus" size={16} />{t('Nouveau plan')}
            </button>
          </h2>
          <p className="small muted adm-users-intro">
            {t('Un plan permet des briques et fixe des limites. Sans plan, rien ne change pour la personne ; une brique coupée pour tous le reste, même dans un plan.')}
          </p>
          {data.plans.length === 0 && <p className="muted small adm-users-empty">{t('Aucun plan pour l’instant.')}</p>}
          {data.plans.map(p => <PlanCard key={p.id} plan={p} data={data} onEdit={() => setEdit(p)} onChanged={load} />)}
        </section>
      )}
      {data && edit && (
        <PlanEditor plan={edit === 'new' ? null : edit} data={data} onClose={() => setEdit(null)}
                    onSaved={async () => { setEdit(null); await load() }} />
      )}
    </>
  )
}

/** Un plan : prix, limites, briques, titulaires et leur consommation, attribution. */
function PlanCard({ plan, data, onEdit, onChanged }: { plan: AdminPlan; data: Data; onEdit: () => void; onChanged: () => Promise<void> }) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const price = priceText(plan.price_cents, locale())
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr('')
    try { await run(fn); await onChanged() } catch (e) { setErr(refusal(e)) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (await confirmDialog({ message: t('Supprimer le plan « {plan} » ?', { plan: plan.label }), confirmLabel: t('Supprimer'), cancelLabel: t('Annuler'), danger: true })) {
      await act(() => deleteChainPlan(plan.id))
    }
  }
  const assign = async (u: AdminUser) => {
    if (await confirmAssign(plan, u, data)) await act(() => assignChainPlan(u.id, plan.id))
  }
  const unassign = async (h: PlanHolder) => {
    if (await confirmDialog({
      message: t('Retirer le plan « {plan} » à {person} ? Ses briques reviennent au réglage global, ses limites sont levées.', { plan: plan.label, person: h.name || h.email }),
      confirmLabel: t('Retirer'), cancelLabel: t('Annuler'), danger: true,
    })) await act(() => assignChainPlan(h.user_id, null))
  }
  return (
    <div className="adm-notif" style={{ alignItems: 'stretch' }}>
      <div className="adm-notif-text" style={{ gap: 10 }}>
        <span className="row" style={{ gap: 8 }}>
          <span className="strong">{plan.label}</span><code className="tiny muted">{plan.code}</code>
          <Pill tone={price ? 'primary' : 'muted'}>{price ?? t('Sans prix')}</Pill>
        </span>
        <span className="small muted">
          {t('Briques permises : {n} sur {total}', { n: knownCount(plan.features, data.bricks), total: data.bricks.length })}
          {data.limits.map(k => <span key={k}> · {t('{label} : {value}', { label: t(limitLabel(k)), value: plan.limits[k] ?? t('sans limite') })}</span>)}
        </span>
        {err && <Msg kind="err">{err}</Msg>}
        <h3 className="adm-sheet-h">{t('Titulaires')}<span className="adm-count">{plan.holders?.length ?? 0}</span></h3>
        {!plan.holders?.length && <span className="small muted">{t('Personne n’a ce plan.')}</span>}
        {plan.holders?.map(h => <HolderRow key={h.user_id} h={h} limits={data.limits} busy={busy} onRemove={() => unassign(h)} />)}
        <PersonSearch label={t('Attribuer à une personne : nom ou e-mail')} onPick={assign} />
      </div>
      <div className="adm-notif-pick" style={{ alignSelf: 'flex-start' }}>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={onEdit}><Icon name="edit" size={16} />{t('Modifier')}</button>
        <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={remove}><Icon name="trash" size={16} />{t('Supprimer')}</button>
      </div>
    </div>
  )
}

/** Avant d'attribuer : les briques que le plan ferme à la personne, et le plan qu'il remplace. */
function confirmAssign(plan: AdminPlan, u: AdminUser, data: Data): Promise<boolean> {
  const person = u.name || u.email
  const current = planOf(data.plans, u.id)
  const closed = closedBy(plan, data.bricks).map(b => brickLabel(b, getLang()))
  const { shown, rest } = preview(closed, CLOSED_SHOWN)
  return confirmDialog({
    title: t('Attribuer « {plan} » à {person} ?', { plan: plan.label, person }),
    message: (
      <span className="col" style={{ gap: 8 }}>
        {current?.id === plan.id && <span>{t('Cette personne a déjà ce plan.')}</span>}
        {current && current.id !== plan.id && <span>{t('Son plan actuel « {plan} » est remplacé.', { plan: current.label })}</span>}
        {closed.length > 0
          ? <span>{t('Ce plan lui ferme les {n} briques qu’il ne contient pas, sauf exception personnelle « activée » : ses automatisations qui les utilisent s’arrêtent.', { n: closed.length })}</span>
          : <span>{t('Ce plan contient toutes les briques du catalogue.')}</span>}
        {shown.length > 0 && <span className="small muted">{rest ? t('{list} et {n} autres.', { list: shown.join(', '), n: rest }) : shown.join(', ')}</span>}
      </span>
    ),
    confirmLabel: t('Attribuer'), cancelLabel: t('Annuler'), danger: closed.length > 0,
  })
}

/** Un titulaire : consommation de chaque limite ce mois-ci. */
function HolderRow({ h, limits, busy, onRemove }: { h: PlanHolder; limits: string[]; busy: boolean; onRemove: () => void }) {
  return (
    <div className="adm-user-feat">
      <span className="row" style={{ gap: 8, justifyContent: 'space-between' }}>
        <span className="col" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong ellipsis">{h.name || h.email}</span>
          <span className="tiny muted ellipsis">{h.email}</span>
          {h.since && <span className="tiny muted">{t('Depuis le {date}', { date: fmtDateTime(h.since) })}</span>}
        </span>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={onRemove}>{t('Retirer le plan')}</button>
      </span>
      {usageLines(h.usage, limits).map(l => (
        <span key={l.key} className="col" style={{ gap: 4 }}>
          <span className="row small" style={{ gap: 8, justifyContent: 'space-between' }}>
            <span>{t(l.label)}</span>
            <span className="row-nw" style={{ gap: 6 }}>
              {l.max == null ? t('{used} (sans limite)', { used: l.used }) : t('{used} / {max}', { used: l.used, max: l.max })}
              {l.full && <Pill tone="warn" dot>{t('Plafond atteint')}</Pill>}
            </span>
          </span>
          {l.max != null && <Progress value={l.used} max={l.max} tone={l.full ? 'warn' : 'primary'} label={t(l.label)} />}
        </span>
      ))}
    </div>
  )
}

/** Création ou modification d'un plan : code, libellé, prix, limites et briques par fournisseur. */
function PlanEditor({ plan, data, onClose, onSaved }: { plan: AdminPlan | null; data: Data; onClose: () => void; onSaved: () => Promise<void> }) {
  const run = useAdmin()
  const [f, setF] = useState<PlanForm>(() => planForm(plan, data.limits))
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const errors = planErrors(f, data.limits)
  const shownErr = (field: string) => (tried ? errors[field] : undefined)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setTried(true)
    if (busy || Object.keys(errors).length) return
    if (plan && !await confirmRemoval(plan, f.features, data.bricks)) return
    setBusy(true); setErr('')
    const body = planBody(f, data.limits)
    try { await run(() => plan ? updateChainPlan(plan.id, body) : createChainPlan(body)); await onSaved() }
    catch (x) { setErr(refusal(x)); setBusy(false) }
  }
  const text = (field: 'code' | 'label' | 'price', label: string, hint?: string) => (
    <label className="field">{label}
      <input className="input" value={f[field]} aria-invalid={!!shownErr(field)} inputMode={field === 'price' ? 'decimal' : undefined}
             autoComplete="off" onChange={e => { const v = e.target.value; setF(x => ({ ...x, [field]: v })) }} />
      {shownErr(field) ? <span className="field-err">{t(shownErr(field) ?? '')}</span> : hint && <span className="field-hint">{hint}</span>}
    </label>
  )
  return (
    <Sheet title={plan ? t('Modifier « {plan} »', { plan: plan.label }) : t('Nouveau plan')} onClose={onClose}>
      <form className="col" style={{ gap: 14 }} onSubmit={submit} noValidate>
        {text('code', t('Code'), t('Lettres minuscules, chiffres, « - » ou « _ ».'))}
        {text('label', t('Libellé'))}
        {text('price', t('Prix indicatif (euros par mois)'), t('Vide : sans prix. Aucun paiement n’est demandé.'))}
        <fieldset className="col" style={{ gap: 10, border: 0, padding: 0, margin: 0 }}>
          <legend className="adm-sheet-h">{t('Limites')}</legend>
          {data.limits.map(k => (
            <label key={k} className="field">{t(limitLabel(k))}
              <input className="input" inputMode="numeric" autoComplete="off" value={f.limits[k] ?? ''} placeholder={t('Sans limite')}
                     aria-invalid={!!shownErr(`limit.${k}`)}
                     onChange={e => { const v = e.target.value; setF(x => ({ ...x, limits: { ...x.limits, [k]: v } })) }} />
              {shownErr(`limit.${k}`) && <span className="field-err">{t(shownErr(`limit.${k}`) ?? '')}</span>}
            </label>
          ))}
        </fieldset>
        <FeaturePicker bricks={data.bricks} features={f.features} retired={unknownFeatures(plan?.features ?? [], data.bricks)}
                       onChange={features => setF(x => ({ ...x, features }))} />
        {err && <Msg kind="err">{err}</Msg>}
        {tried && Object.keys(errors).length > 0 && <Msg kind="err">{t('Corrigez les champs signalés.')}</Msg>}
        <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="btn" disabled={busy} onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : plan ? t('Enregistrer') : t('Créer le plan')}</button>
        </div>
      </form>
    </Sheet>
  )
}

/** Avant d'enregistrer un plan attribué : les briques retirées se ferment à tous ses titulaires. */
async function confirmRemoval(plan: AdminPlan, features: string[], bricks: AdminBrick[]): Promise<boolean> {
  const holders = plan.holders?.length ?? 0
  const removed = removedFeatures(plan.features, features, bricks, getLang())
  if (!holders || !removed.length) return true
  const { shown, rest } = preview(removed, CLOSED_SHOWN)
  return confirmDialog({
    title: t('Retirer {n} briques de « {plan} » ?', { n: removed.length, plan: plan.label }),
    message: (
      <span className="col" style={{ gap: 8 }}>
        <span>{t('Elles se ferment pour les {n} titulaires du plan, sauf exception personnelle « activée » : leurs automatisations qui les utilisent s’arrêtent.', { n: holders })}</span>
        <span className="small muted">{rest ? t('{list} et {n} autres.', { list: shown.join(', '), n: rest }) : shown.join(', ')}</span>
      </span>
    ),
    confirmLabel: t('Retirer et enregistrer'), cancelLabel: t('Annuler'), danger: true,
  })
}

/** Briques permises par le plan, groupées par fournisseur, avec « tout » et « rien » par groupe ; `retired` : clés du
 *  plan absentes du catalogue, listées à part pour pouvoir les décocher. */
function FeaturePicker({ bricks, features, retired, onChange }: {
  bricks: AdminBrick[]; features: string[]; retired: string[]; onChange: (f: string[]) => void
}) {
  return (
    <fieldset className="col" style={{ gap: 10, border: 0, padding: 0, margin: 0 }}>
      <legend className="adm-sheet-h">{t('Briques permises : {n} sur {total}', { n: knownCount(features, bricks), total: bricks.length })}</legend>
      {brickGroups(bricks).map(g => {
        const keys = g.items.map(b => b.feature)
        const state = groupState(features, keys)
        return (
          <details key={g.provider} className="adm-user-feat">
            <summary className="row" style={{ gap: 8, justifyContent: 'space-between', cursor: 'pointer' }}>
              <span className="strong">{t(providerLabel(g.provider))}</span>
              <span className="tiny muted">{t('{n} sur {total}', { n: keys.filter(k => features.includes(k)).length, total: keys.length })}</span>
            </summary>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn btn-sm" disabled={state === 'all'} onClick={() => onChange(withFeatures(features, keys, true))}>{t('Tout')}</button>
              <button type="button" className="btn btn-sm" disabled={state === 'none'} onClick={() => onChange(withFeatures(features, keys, false))}>{t('Rien')}</button>
            </div>
            {g.items.map(b => (
              <label key={b.key} className="row-nw small" style={{ gap: 8 }}>
                <input type="checkbox" checked={features.includes(b.feature)} onChange={e => onChange(withFeatures(features, [b.feature], e.target.checked))} />
                <span className="col" style={{ gap: 0, minWidth: 0 }}>
                  <span>{brickLabel(b, getLang())}{!b.usable && <span className="muted"> · {t('Inutilisable')}</span>}</span>
                  <code className="tiny muted ellipsis">{b.key}</code>
                </span>
              </label>
            ))}
          </details>
        )
      })}
      {retired.length > 0 && (
        <div className="adm-user-feat" role="group" aria-label={t('Briques retirées du catalogue')}>
          <span className="strong">{t('Briques retirées du catalogue')}</span>
          {retired.map(k => (
            <label key={k} className="row-nw small" style={{ gap: 8 }}>
              <input type="checkbox" checked={features.includes(k)} onChange={e => onChange(withFeatures(features, [k], e.target.checked))} />
              <code className="tiny ellipsis">{k}</code>
            </label>
          ))}
        </div>
      )}
    </fieldset>
  )
}
