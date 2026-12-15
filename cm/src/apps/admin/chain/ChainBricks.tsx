// Administration → Chain Maker → Briques (/admin/chain) : chaque brique du catalogue, utilisable ou non, avec sa fiche
// (type, fournisseur, version, entrées, sorties, coût, effet), son réglage global, les exceptions par personne, le
// nombre de règles qui la citent et les plans qui la permettent. Le droit d'une brique se décide dans l'ordre
// exception → coupure globale → plan → activation globale → règle automatique (docs/CM_CHAIN_PLANS.md §2) : une
// coupure globale vaut pour tous sauf les exceptions « activée ».
import { useEffect, useRef, useState } from 'react'
import { type AdminUser } from '../../../lib/admin-public-api'
import { getAdminUsers, setFeatureDefault, setUserFeature } from '../api'
import { getChainBricks, type AdminBrick, type BrickException } from './api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { fmtDateTime } from '../../../lib/format'
import { getLang, t } from '../../../lib/i18n'
import {
  KINDS, KIND_LABEL, NO_FILTER, brickGroups, brickLabel, brickSummary, costLines, effectLabel, exceptionCounts,
  filterBricks, providerLabel, providersOf, type BrickFilter,
} from './chain-logic'
import { Pill, errorText, useAdmin } from '../shared'
import { enabledOf, globalChoiceOf, type GlobalChoice } from '../users'

const PEOPLE_SHOWN = 8
const SEARCH_MIN = 2

export default function ChainBricks() {
  const run = useAdmin()
  const [bricks, setBricks] = useState<AdminBrick[] | null>(null)
  const [err, setErr] = useState('')
  const [filter, setFilter] = useState<BrickFilter>(NO_FILTER)
  const load = async () => {
    try { setBricks((await run(getChainBricks)).bricks); setErr('') } catch (e) { setErr(errorText(e)) }
  }
  useEffect(() => { run(getChainBricks).then(d => setBricks(d.bricks)).catch(e => setErr(errorText(e))) }, [run])

  const shown = bricks ? filterBricks(bricks, filter) : []
  return (
    <>
      {err && <Msg kind="err">{err}</Msg>}
      {!bricks && !err && <Skeleton h={120} n={3} />}
      {bricks && (
        <section className="card card-flush" aria-labelledby="chain-bricks-head">
          <h2 id="chain-bricks-head" className="adm-cat-head">{t('Briques')}<span className="adm-count">{bricks.length}</span></h2>
          <BrickTools bricks={bricks} filter={filter} onChange={setFilter} />
          {shown.length === 0 && <p className="muted small adm-users-empty">{t('Aucune brique ne correspond.')}</p>}
          {brickGroups(shown).map(g => (
            <div key={g.provider} role="group" aria-label={t(providerLabel(g.provider))}>
              <h3 className="adm-sheet-h" style={{ padding: '8px 16px 0' }}>{t(providerLabel(g.provider))}</h3>
              {g.items.map(b => <BrickRow key={b.key} b={b} onChanged={load} />)}
            </div>
          ))}
        </section>
      )}
    </>
  )
}

/** Recherche, type et fournisseur. */
function BrickTools({ bricks, filter, onChange }: { bricks: AdminBrick[]; filter: BrickFilter; onChange: (f: BrickFilter) => void }) {
  return (
    <div className="adm-users-tools">
      <label className="adm-users-search">
        <Icon name="search" size={16} />
        <input type="search" value={filter.q} onChange={e => onChange({ ...filter, q: e.target.value })}
               placeholder={t('Nom, clé ou phrase')} aria-label={t('Rechercher une brique')} />
      </label>
      <select className="input" value={filter.kind} aria-label={t('Type')} style={{ maxWidth: 220 }}
              onChange={e => onChange({ ...filter, kind: e.target.value as BrickFilter['kind'] })}>
        <option value="all">{t('Tous les types')}</option>
        {KINDS.map(k => <option key={k} value={k}>{t(KIND_LABEL[k])}</option>)}
      </select>
      <select className="input" value={filter.provider} aria-label={t('Fournisseur')} style={{ maxWidth: 320 }}
              onChange={e => onChange({ ...filter, provider: e.target.value })}>
        <option value="all">{t('Tous les fournisseurs')}</option>
        {providersOf(bricks).map(p => <option key={p} value={p}>{t(providerLabel(p))}</option>)}
      </select>
    </div>
  )
}

/** Une brique : résumé, réglage global, fiche et exceptions. */
function BrickRow({ b, onChanged }: { b: AdminBrick; onChanged: () => Promise<void> }) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const name = brickLabel(b, getLang())
  const ex = exceptionCounts(b)
  const pick = async (c: GlobalChoice) => {
    if (busy || c === globalChoiceOf(b)) return
    if (c !== 'auto' && !await confirmDialog({
      message: c === 'on'
        ? t('Activer « {name} » pour tout le monde ? Les plans et les exceptions restent.', { name })
        : t('Couper « {name} » pour tout le monde ? Les automatisations qui l’utilisent s’arrêtent (déclencheur muet, action ignorée), même pour les titulaires d’un plan qui la permet. Les exceptions « activée » restent.', { name }),
      confirmLabel: c === 'on' ? t('Activer pour tous') : t('Couper pour tous'), cancelLabel: t('Annuler'), danger: c === 'off',
    })) return
    setBusy(true); setErr('')
    try { await run(() => setFeatureDefault(b.feature, enabledOf(c))); await onChanged() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <div className={`adm-notif${b.default != null ? ' modified' : ''}`}>
      <div className="adm-notif-text">
        <span className="row" style={{ gap: 8 }}>
          <span className="strong">{name}</span>
          <Pill tone="info">{t(KIND_LABEL[b.kind])}</Pill>
          <Pill>{t('v{n}', { n: b.version })}</Pill>
          {!b.usable && <Pill tone="warn" dot>{t('Inutilisable')}</Pill>}
        </span>
        <code className="tiny muted">{b.key}</code>
        <span className="small">{brickSummary(b, getLang())}</span>
        <span className="tiny muted">
          {t('Règles qui l’utilisent : {n}', { n: b.rules })} · {b.plans.length ? t('Plans : {plans}', { plans: b.plans.map(p => p.label).join(', ') }) : t('Dans aucun plan')}
          {(ex.on > 0 || ex.off > 0) && <> · {t('Exceptions : {on} activées, {off} désactivées', { on: ex.on, off: ex.off })}</>}
        </span>
        {err && <Msg kind="err">{err}</Msg>}
        <details className="adm-feat-info">
          <summary className="tiny muted"><Icon name="info" size={14} />{t('Fiche et exceptions')}</summary>
          <BrickFacts b={b} />
          <Exceptions b={b} onChanged={onChanged} />
        </details>
      </div>
      <div className="adm-notif-pick">
        <Seg label={t('Réglage de « {name} »', { name })} value={globalChoiceOf(b)} onChange={pick}
             options={[['auto', t('Auto')], ['on', t('Activée pour tous')], ['off', t('Coupée pour tous')]]} />
      </div>
    </div>
  )
}

/** Fiche : entrées, sorties, coût, effet, règle automatique. */
function BrickFacts({ b }: { b: AdminBrick }) {
  const cost = costLines(b.cost)
  return (
    <dl className="adm-user-facts">
      <div><dt>{t('Fournisseur')}</dt><dd>{t(providerLabel(b.provider))}</dd></div>
      <div><dt>{t('Effet')}</dt><dd>{t(effectLabel(b.effect))}</dd></div>
      <div><dt>{t('Automatique')}</dt><dd>{t(b.auto)}</dd></div>
      <div>
        <dt>{t('Entrées')}</dt>
        <dd>{b.inputs.length ? b.inputs.map(i => (
          <span key={i.name} className="row small" style={{ gap: 6 }}>
            <code>{i.name}</code><span className="muted">{i.type}</span>
            {i.required && <Pill tone="warn">{t('requis')}</Pill>}
            {i.title && i.title !== i.name && <span className="muted">{i.title}</span>}
          </span>
        )) : t('Aucune')}</dd>
      </div>
      <div>
        <dt>{t('Sorties')}</dt>
        <dd>{b.outputs.length ? b.outputs.map(o => (
          <span key={o.name} className="row small" style={{ gap: 6 }}><code>{o.name}</code><span className="muted">{o.type}</span></span>
        )) : t('Aucune')}</dd>
      </div>
      <div>
        <dt>{t('Coût par exécution')}</dt>
        <dd>{cost.length ? cost.map(c => <span key={c.resource} className="row small">{t('{label} : {n}', { label: t(c.label), n: c.units })}</span>) : t('Aucun')}</dd>
      </div>
    </dl>
  )
}

/** Exceptions par personne : ouvrir ou couper la brique pour elle seule, ou revenir au défaut. */
function Exceptions({ b, onChanged }: { b: AdminBrick; onChanged: () => Promise<void> }) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [adding, setAdding] = useState<AdminUser | null>(null)
  const name = brickLabel(b, getLang())
  const put = async (userId: number, person: string, enabled: boolean | null, note?: string | null) => {
    if (enabled === false && !await confirmDialog({
      message: t('Couper « {name} » pour {person} ? Ses automatisations qui l’utilisent s’arrêtent ; les autres personnes ne changent pas.', { name, person }),
      confirmLabel: t('Couper pour cette personne'), cancelLabel: t('Annuler'), danger: true,
    })) return
    setBusy(true); setErr('')
    try { await run(() => setUserFeature(userId, b.feature, enabled, note)); setAdding(null); await onChanged() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <section className="col" style={{ gap: 8 }} aria-label={t('Exceptions de « {name} »', { name })}>
      <h4 className="adm-sheet-h">{t('Exceptions')}</h4>
      {err && <Msg kind="err">{err}</Msg>}
      {b.exceptions.length === 0 && <span className="small muted">{t('Aucune exception : le réglage global et les plans s’appliquent.')}</span>}
      {b.exceptions.map(e => <ExceptionRow key={`${e.user_id}-${e.note ?? ''}`} e={e} busy={busy} onPut={(en, note) => put(e.user_id, e.name || e.email, en, note)} />)}
      {adding ? (
        <div className="adm-user-feat">
          <span className="strong">{adding.name || adding.email}</span>
          <span className="small muted">{adding.email}</span>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => put(adding.id, adding.name || adding.email, true)}>{t('Activer pour cette personne')}</button>
            <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={() => put(adding.id, adding.name || adding.email, false)}>{t('Couper pour cette personne')}</button>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setAdding(null)}>{t('Annuler')}</button>
          </div>
        </div>
      ) : (
        <PersonSearch label={t('Ajouter une exception : nom ou e-mail')} onPick={setAdding} />
      )}
    </section>
  )
}

function ExceptionRow({ e, busy, onPut }: { e: BrickException; busy: boolean; onPut: (enabled: boolean | null, note?: string | null) => void }) {
  const [note, setNote] = useState(e.note || '')
  const row = useRef<HTMLDivElement>(null)
  const aimed = useRef(false)
  const typed = () => note.trim() || null
  // Un clic sur un bouton de la ligne envoie lui-même la note tapée : l'enregistrer aussi à la sortie du champ ferait
  // deux écritures, et l'écriture en cours désactiverait le bouton avant son clic. Safari ne donne pas le focus au
  // bouton cliqué (relatedTarget null) : le bouton visé est noté dès l'appui.
  const leave = (next: EventTarget | null) => {
    if (aimed.current || (next instanceof HTMLButtonElement && row.current?.contains(next))) return
    if ((typed() ?? '') !== (e.note || '')) onPut(e.enabled, typed())
  }
  const press = (enabled: boolean | null, withNote: boolean) => {
    aimed.current = false
    onPut(enabled, withNote ? typed() : undefined)
  }
  const aim = () => { aimed.current = true }
  return (
    <div className="adm-user-feat" ref={row}>
      <span className="row" style={{ gap: 8, justifyContent: 'space-between' }}>
        <span className="col" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong ellipsis">{e.name || e.email}</span>
          <span className="tiny muted ellipsis">{e.email}</span>
        </span>
        <Pill tone={e.enabled ? 'ok' : 'danger'} dot>{e.enabled ? t('Activée pour elle') : t('Coupée pour elle')}</Pill>
      </span>
      {e.updated_at && <span className="tiny muted">{t('Modifiée le {date}', { date: fmtDateTime(e.updated_at) })}</span>}
      <input type="text" className="input" maxLength={300} value={note} onChange={ev => setNote(ev.target.value)}
             placeholder={t('Note (facultative)')} aria-label={t('Note pour {person}', { person: e.name || e.email })}
             onFocus={() => { aimed.current = false }} onBlur={ev => leave(ev.relatedTarget)} />
      <div className="row" style={{ gap: 8 }}>
        {e.enabled
          ? <button type="button" className="btn btn-sm btn-danger" disabled={busy} onPointerDown={aim} onClick={() => press(false, true)}>{t('Couper pour cette personne')}</button>
          : <button type="button" className="btn btn-sm" disabled={busy} onPointerDown={aim} onClick={() => press(true, true)}>{t('Activer pour cette personne')}</button>}
        <button type="button" className="btn btn-sm" disabled={busy} onPointerDown={aim} onClick={() => press(null, false)}>{t('Retour au défaut')}</button>
      </div>
    </div>
  )
}

/** Recherche d'une personne de CM (nom ou e-mail), à partir de deux caractères. */
export function PersonSearch({ label, onPick }: { label: string; onPick: (u: AdminUser) => void }) {
  const run = useAdmin()
  const [q, setQ] = useState('')
  const [found, setFound] = useState<AdminUser[]>([])
  const [err, setErr] = useState('')
  const seq = useRef(0)
  const query = q.trim()
  useEffect(() => {
    if (query.length < SEARCH_MIN) return
    const n = ++seq.current
    const h = window.setTimeout(() => {
      run(() => getAdminUsers({ q: query }))
        .then(d => { if (n === seq.current) { setFound(d.items.slice(0, PEOPLE_SHOWN)); setErr('') } })
        .catch(e => { if (n === seq.current) setErr(errorText(e)) })
    }, 250)
    return () => window.clearTimeout(h)
  }, [query, run])
  const open = query.length >= SEARCH_MIN
  return (
    <div className="col" style={{ gap: 6 }}>
      <label className="adm-users-search">
        <Icon name="search" size={16} />
        <input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={label} aria-label={label} />
      </label>
      {open && err && <Msg kind="err">{err}</Msg>}
      {open && !err && found.length === 0 && <span className="small muted">{t('Personne ne correspond.')}</span>}
      {open && found.length > 0 && (
        <ul className="col" style={{ gap: 4, listStyle: 'none', margin: 0, padding: 0 }}>
          {found.map(u => (
            <li key={u.id}>
              <button type="button" className="btn btn-sm" style={{ width: '100%', justifyContent: 'flex-start' }}
                      onClick={() => { onPick(u); setQ('') }}>
                <span className="ellipsis">{u.name || u.email}</span><span className="tiny muted ellipsis">{u.email}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
