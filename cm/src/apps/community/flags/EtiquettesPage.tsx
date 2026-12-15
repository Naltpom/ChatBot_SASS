// Page /commentaires/etiquettes (docs/CM_FLAGS.md §4) : le catalogue des étiquettes d'un tiroir.
// - Système : fournies par Chapote, en lecture seule ;
// - Tous mes comptes et Comptes et groupes (même formulaire de portée que les mots-clés) : création, modification,
//   archivage ; Archivées : rétablir ;
// - Proposées (inventées par une routine) : Valider ou Refuser ;
// - « Classer à partir du » : tout l'historique ou une date, par défaut et par compte (file « À classer »).
// Gérer le catalogue et les réglages = administrateur du tiroir ; sinon la page se lit sans boutons. Fonction fermée
// (GET /api/cm/config → features.flags faux) : la page le dit.
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PLATFORM_LABEL, type Account } from '../../../lib/api.ts'
import {
  approveFlag, createFlag, getFlags, getFlagSettings, putFlagSettings, rejectFlag, updateFlag, type Flag, type FlagSettings,
} from '../api'
import { accountKey, drawerChoices } from '../../../core/socle/accounts.ts'
import { dayKey } from '../../../core/socle/dates.ts'
import { errText, FlagForm, FlagTag, flagValueLabel, forgetCatalogs, KIND_LABEL, REPLY_LABEL, useFlagsOn, useIsAdmin } from './Flags'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { can } from '../../../platforms'
import { useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'

const scopedFlag = (f: Flag) => f.accounts.length > 0 || f.groups.length > 0

/** Une étiquette : puce, type, valeur, mode de réponse, portée ; actions à droite. */
function FlagRow({ f, where, children }: { f: Flag; where?: string[]; children?: ReactNode }) {
  const vl = flagValueLabel(f)
  return (
    <li className="flag-row">
      <div className="grow col" style={{ gap: 4 }}>
        <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
          <FlagTag f={f} />
          <span className="tiny muted">{t(KIND_LABEL[f.kind] || 'Autre')}{vl ? ` · ${t('valeur : {v}', { v: vl })}` : ''} · {t(REPLY_LABEL[f.reply_mode] || 'Réponse suggérée')}</span>
        </span>
        {where && where.length > 0 && <span className="tiny muted">{t('Où : {list}', { list: where.join(', ') })}</span>}
        {f.description && <span className="tiny muted flag-desc">{f.description}</span>}
      </div>
      {children && <div className="row-nw flag-row-actions" style={{ gap: 6 }}>{children}</div>}
    </li>
  )
}

/** Date du réglage (UTC sans fuseau côté serveur) → valeur d'un champ date (jour local). */
function toDay(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
  if (Number.isNaN(d.getTime())) return ''
  return dayKey(d)
}
/** Jour choisi (minuit, heure locale) → date ISO envoyée au serveur. */
const fromDay = (day: string) => new Date(`${day}T00:00:00`).toISOString()

/** Un réglage « Classer à partir du » : tout l'historique, ou une date. */
function SinceRow({ label, value, inherited, disabled, onSave }: {
  label: string; value: string | null; inherited?: boolean; disabled: boolean; onSave: (v: string | null) => Promise<void>
}) {
  const [mode, setMode] = useState<'all' | 'date'>(value ? 'date' : 'all')
  const [day, setDay] = useState(toDay(value))
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const valueChanged = useChanged(value)
  if (valueChanged) { setMode(value ? 'date' : 'all'); setDay(toDay(value)) }
  // Choix en cours : null = tout l'historique, un jour, ou undefined (date pas encore choisie).
  const chosen = mode === 'all' ? null : day || undefined
  const changed = chosen !== undefined && chosen !== (value ? toDay(value) : null)
  return (
    <li className="flag-since">
      <span className="grow small strong ellipsis">{label}{inherited && <span className="tiny muted"> · {t('réglage par défaut')}</span>}</span>
      <select className="select select-sm" aria-label={t('Classer à partir du')} value={mode} disabled={disabled}
              onChange={e => { setMode(e.target.value as 'all' | 'date'); setMsg(null) }}>
        <option value="all">{t('Tout l’historique')}</option>
        <option value="date">{t('À partir d’une date')}</option>
      </select>
      {mode === 'date' && <input className="input select-sm" type="date" aria-label={t('Date')} value={day} disabled={disabled} onChange={e => { setDay(e.target.value); setMsg(null) }} />}
      {!disabled && changed && (
        <button type="button" className="btn btn-sm" disabled={busy} onClick={async () => {
          setBusy(true); setMsg(null)
          try { await onSave(chosen ? fromDay(chosen) : null); setMsg({ kind: 'ok', text: t('Enregistré.') }) } catch (e) { setMsg({ kind: 'err', text: errText(e) }) } finally { setBusy(false) }
        }}>{t('Enregistrer')}</button>
      )}
      {msg && <span className={msg.kind === 'err' ? 'tiny field-err' : 'tiny muted'} role="status">{msg.text}</span>}
    </li>
  )
}

export default function Flags() {
  const flagsOn = useFlagsOn()
  const { accounts: mine, groups: allGroups } = useSession()
  const isAdmin = useIsAdmin()
  // Comptes dont on lit les commentaires ; un tiroir par propriétaire (le mien d'abord), choix s'il y en a plusieurs.
  const readable = mine.filter(a => can(a.platform, 'comments', true))
  const spaces = drawerChoices(readable)
  const [org, setOrg] = useState<number | null>(spaces[0]?.org ?? null)
  const spacesChanged = useChanged(spaces.map(d => d.org).join(','))
  if (spacesChanged && spaces.length && !spaces.some(d => d.org === org)) setOrg(spaces[0].org)
  const accountsHere: Account[] = readable.filter(a => (a.org_id ?? null) === org)
  const groupsHere = allGroups.filter(g => (g.org_id ?? null) === org)
  const admin = isAdmin(org)
  const [flags, setFlags] = useState<Flag[] | null>(null)
  const [settings, setSettings] = useState<FlagSettings | null>(null)
  const [err, setErr] = useState('')
  const [adding, setAdding] = useState<'all' | 'scoped' | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const [tick, setTick] = useState(0)
  const flagsChanged = useChanged(org, flagsOn, tick)
  if (flagsChanged && flagsOn) setErr('')
  useEffect(() => {
    if (!flagsOn) return
    getFlags(org, { status: 'all' }).then(setFlags).catch(e => setErr(errText(e)))
    getFlagSettings(org).then(setSettings).catch(() => setSettings(null))
  }, [org, flagsOn, tick])
  const reload = () => { forgetCatalogs(); setTick(n => n + 1) }
  const act = async (fn: () => Promise<unknown>) => { setErr(''); try { await fn(); reload() } catch (e) { setErr(errText(e)) } }

  const head = (
    <div className="page-head">
      <div>
        <Link className="btn btn-sm btn-ghost" to="/commentaires" style={{ marginLeft: -12 }}><Icon name="left" size={16} />{t('Commentaires')}</Link>
        <h1>{t('Étiquettes')}</h1>
        <p>{t('Classez les commentaires : remerciements, questions, demandes, spam… Vous ou vos routines posez les étiquettes ; la vue « Trier » de la page Commentaires les pose au clavier.')}</p>
      </div>
    </div>
  )
  if (!flagsOn) return <>{head}<Empty title={t('Les étiquettes ne sont pas encore ouvertes pour votre compte')} icon="tag">{t('Cette fonction arrive bientôt.')}</Empty></>
  if (!readable.length) return <>{head}<Empty title={t('Aucun compte dont on lit les commentaires')} icon="tag">{t('Connectez un compte YouTube, Instagram, Threads ou une Page Facebook.')}</Empty></>

  const list = flags || []
  const system = list.filter(f => f.system && f.status === 'active')
  const proposed = list.filter(f => !f.system && f.status === 'proposed')
  const drawer = list.filter(f => !f.system && f.status === 'active' && !scopedFlag(f))
  const scoped = list.filter(f => !f.system && f.status === 'active' && scopedFlag(f))
  const archived = list.filter(f => !f.system && f.status === 'archived')
  const canEditFlag = (f: Flag) => admin && f.can_edit !== false
  const where = (f: Flag) => [
    ...f.groups.map(id => groupsHere.find(g => g.id === id)?.name).filter((x): x is string => !!x).map(name => t('Groupe « {g} »', { g: name })),
    ...f.accounts.map(k => { const a = accountsHere.find(x => accountKey(x) === k); return a ? `${a.name || a.username || k} (${PLATFORM_LABEL[a.platform]})` : k }),
  ]
  const editRow = (f: Flag, isScoped: boolean) => (editing === f.id
    ? <li key={f.id}><FlagForm flag={f} scoped={isScoped} accounts={accountsHere} groups={groupsHere} onCancel={() => setEditing(null)}
                               onSave={async b => { await updateFlag(org, f.id, b); setEditing(null); reload() }} /></li>
    : (
      <FlagRow key={f.id} f={f} where={isScoped ? where(f) : undefined}>
        {canEditFlag(f) && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(f.id)}><Icon name="edit" size={16} />{t('Modifier')}</button>}
        {canEditFlag(f) && <button type="button" className="btn btn-sm btn-ghost" onClick={() => act(() => updateFlag(org, f.id, { status: 'archived' }))}>{t('Archiver')}</button>}
      </FlagRow>
    ))
  const addForm = (kind: 'all' | 'scoped') => (adding === kind
    ? <FlagForm scoped={kind === 'scoped'} accounts={accountsHere} groups={groupsHere} onCancel={() => setAdding(null)}
                onSave={async b => {
                  const f = await createFlag(org, b)
                  setAdding(null); reload()
                  if (f.existing) setErr(t('Une étiquette de ce nom existe déjà : « {label} ».', { label: f.label }))
                }} />
    : admin && <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => { setAdding(kind); setEditing(null) }}><Icon name="plus" size={16} />{t('Créer une étiquette')}</button>)
  const accountSince = (a: Account) => settings?.accounts.find(x => x.account === accountKey(a))

  return (
    <div className="col" style={{ gap: 18 }}>
      {head}
      {spaces.length > 1 && (
        <select className="select" aria-label={t('Étiquettes de')} value={org ?? ''} onChange={e => { setOrg(e.target.value ? Number(e.target.value) : null); setFlags(null); setSettings(null) }}>
          {spaces.map(d => <option key={d.org ?? ''} value={d.org ?? ''}>{d.mine ? t('Mes comptes') : t('Comptes de {name}', { name: d.owner || t('quelqu’un') })}</option>)}
        </select>
      )}
      {!admin && <Msg>{t('Seul l’administrateur de ces comptes gère les étiquettes : vous les voyez sans pouvoir les changer.')}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {!flags && !err && <Skeleton h={90} n={3} />}
      {flags && (
        <>
          {proposed.length > 0 && (
            <section className="card col flag-section" aria-labelledby="fl-proposed">
              <h2 id="fl-proposed">{t('Proposées')}</h2>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Inventées par une routine : déjà utilisables, elles attendent votre accord. Refusée, une étiquette perd ses poses et n’est plus jamais reproposée.')}</p>
              <ul className="flag-list">
                {proposed.map(f => (
                  <FlagRow key={f.id} f={f} where={scopedFlag(f) ? where(f) : undefined}>
                    {admin && <button type="button" className="btn btn-sm btn-primary" onClick={() => act(() => approveFlag(org, f.id))}><Icon name="check" size={16} />{t('Valider')}</button>}
                    {admin && <button type="button" className="btn btn-sm btn-ghost btn-danger" onClick={() => act(() => rejectFlag(org, f.id))}>{t('Refuser')}</button>}
                  </FlagRow>
                ))}
              </ul>
            </section>
          )}
          <section className="card col flag-section" aria-labelledby="fl-all">
            <h2 id="fl-all">{t('Tous mes comptes')}</h2>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Vos étiquettes, sur tous vos comptes.')}</p>
            {drawer.length > 0 ? <ul className="flag-list">{drawer.map(f => editRow(f, false))}</ul>
              : <p className="small muted" style={{ margin: 0 }}>{t('Aucune étiquette à vous pour l’instant.')}</p>}
            {addForm('all')}
          </section>
          <section className="card col flag-section" aria-labelledby="fl-scoped">
            <h2 id="fl-scoped">{t('Comptes et groupes')}</h2>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Des étiquettes pour certains comptes seulement (par exemple « Demande de morceau » pour vos comptes de musique).')}</p>
            {scoped.length > 0 ? <ul className="flag-list">{scoped.map(f => editRow(f, true))}</ul>
              : <p className="small muted" style={{ margin: 0 }}>{t('Aucune étiquette limitée à certains comptes.')}</p>}
            {addForm('scoped')}
          </section>
          <section className="card col flag-section" aria-labelledby="fl-system">
            <h2 id="fl-system">{t('Système')}</h2>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Fournies par Chapote pour tout le monde : elles ne se modifient pas.')}</p>
            <ul className="flag-list">{system.map(f => <FlagRow key={f.id} f={f} />)}</ul>
          </section>
          <section className="card col flag-section" aria-labelledby="fl-since">
            <h2 id="fl-since">{t('Classer à partir du')}</h2>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Les commentaires publiés avant cette date ne vont pas dans la file « À classer ».')}</p>
            {!settings && <Skeleton h={44} n={2} />}
            {settings && (
              <ul className="flag-list">
                <SinceRow label={t('Par défaut')} value={settings.default.classify_since} disabled={!admin}
                          onSave={async v => { await putFlagSettings(org, { classify_since: v }); setSettings(await getFlagSettings(org)) }} />
                {accountsHere.map(a => {
                  const own = accountSince(a)
                  return (
                    <SinceRow key={accountKey(a)} label={`${a.name || a.username || accountKey(a)} · ${PLATFORM_LABEL[a.platform]}`}
                              value={own ? own.classify_since : settings.default.classify_since} inherited={!own} disabled={!admin}
                              onSave={async v => { await putFlagSettings(org, { account: accountKey(a), classify_since: v }); setSettings(await getFlagSettings(org)) }} />
                  )
                })}
              </ul>
            )}
          </section>
          {archived.length > 0 && (
            <section className="card col flag-section" aria-labelledby="fl-archived">
              <h2 id="fl-archived">{t('Archivées')}</h2>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Elles ne sont plus proposées pour classer. Rétablissez-en une pour l’utiliser à nouveau.')}</p>
              <ul className="flag-list">
                {archived.map(f => (
                  <FlagRow key={f.id} f={f} where={scopedFlag(f) ? where(f) : undefined}>
                    {canEditFlag(f) && <button type="button" className="btn btn-sm btn-ghost" onClick={() => act(() => updateFlag(org, f.id, { status: 'active' }))}>{t('Rétablir')}</button>}
                  </FlagRow>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  )
}
