// Administration → Utilisateurs (/admin/utilisateurs) : les fonctionnalités de la plateforme (réglage global : règle
// automatique, activée ou désactivée pour tous), les personnes inscrites (recherche, filtres) et la fiche de chacune
// (accès bêta, exceptions par fonctionnalité). Onglet « Liste d'attente » (/admin/utilisateurs/attente) : l'ancienne
// page Bêta et lancement (pages/BetaAdmin.tsx). Le registre des fonctionnalités vient de l'API : rien n'est en dur ici.
// API : GET/PUT /api/cm/admin/features, GET /api/cm/admin/users, PUT /api/cm/admin/users/{id}/features/{key}
// (api/src/services/cm_features.py) ; accès bêta : POST /api/cm/launch/admin/{id}/access.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { setBetaAccess } from '../../api'
import {
  getAdminUsers, setFeatureDefault, setUserFeature,
  type AdminFeature, type AdminUser, type AdminUsers, type UsersFilter,
} from '../../api/admin'
import { confirmDialog } from '../../components/confirm'
import { Icon, Msg, Seg, Sheet, Skeleton } from '../../components/ui'
import { fmtDateTime } from '../../format'
import { t } from '../../i18n'
import BetaAdmin from '../BetaAdmin'
import { AdminHead, Pill, errorText, useAdmin } from './shared'
import {
  SOURCE_LABEL, badgesOf, choiceOf, defaultLabel, enabledOf, globalChoiceOf, overridesOf, withChoice,
  type Choice, type GlobalChoice,
} from './users-logic'

const FILTERS: [UsersFilter, string][] = [
  ['all', 'Tous'], ['superadmin', 'Superadmins'], ['waitlist', 'Liste d’attente'], ['beta', 'Bêta'], ['override', 'Exceptions'],
]

export default function AdminUsersPage({ tab = 'people' }: { tab?: 'people' | 'waitlist' }) {
  const nav = useNavigate()
  return (
    <div className="col" style={{ gap: 18 }}>
      <AdminHead title={t('Utilisateurs')} />
      <Seg label={t('Vue')} value={tab} onChange={v => nav(v === 'waitlist' ? '/admin/utilisateurs/attente' : '/admin/utilisateurs')}
           options={[['people', t('Personnes')], ['waitlist', t('Liste d’attente')]]} />
      {tab === 'waitlist' ? <BetaAdmin embedded /> : <People />}
    </div>
  )
}

function People() {
  const run = useAdmin()
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<UsersFilter>('all')
  const [data, setData] = useState<AdminUsers | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  const [open, setOpen] = useState<number | null>(null)
  const seq = useRef(0)

  const load = async () => {
    const n = ++seq.current
    try {
      const d = await run(() => getAdminUsers({ q: q.trim() || undefined, filter }))
      if (n === seq.current) { setData(d); setErr('') }
    } catch (e) { if (n === seq.current) setErr(errorText(e)) }
  }
  useEffect(() => { const h = window.setTimeout(load, q ? 250 : 0); return () => window.clearTimeout(h) }, [q, filter]) // eslint-disable-line react-hooks/exhaustive-deps

  const loadMore = async () => {
    if (!data) return
    setMore(true)
    try {
      const d = await run(() => getAdminUsers({ q: q.trim() || undefined, filter, offset: data.items.length }))
      setData({ ...d, items: [...data.items, ...d.items.filter(u => !data.items.some(x => x.id === u.id))] })
    } catch (e) { setErr(errorText(e)) } finally { setMore(false) }
  }

  const features = data?.features || []
  const putUser = (u: AdminUser) => setData(d => d && { ...d, items: d.items.map(x => x.id === u.id ? u : x) })
  const putFeature = (f: AdminFeature) => setData(d => d && { ...d, features: d.features.map(x => x.key === f.key ? f : x) })
  const current = data?.items.find(u => u.id === open) || null

  return (
    <>
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={180} n={2} />}
      {data && features.length > 0 && <Features features={features} onChange={putFeature} onReload={load} />}
      {data && (
        <section className="card card-flush" aria-labelledby="users-head">
          <h2 id="users-head" className="adm-cat-head">{t('Personnes')}<span className="adm-count">{data.total}</span></h2>
          <div className="adm-users-tools">
            <label className="adm-users-search">
              <Icon name="search" size={16} />
              <input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t('Nom ou e-mail')} aria-label={t('Rechercher une personne')} />
            </label>
            <Seg label={t('Filtre')} value={filter} onChange={setFilter} options={FILTERS.map(([v, l]) => [v, t(l)])} />
          </div>
          {data.items.length === 0 && <p className="muted small adm-users-empty">{t('Personne ne correspond.')}</p>}
          <ul className="adm-users-cards">
            {data.items.map(u => (
              <li key={u.id}><UserCard u={u} features={features} onOpen={() => setOpen(u.id)} /></li>
            ))}
          </ul>
          {data.items.length > 0 && <UsersTable users={data.items} features={features} onOpen={id => setOpen(id)} />}
          {data.items.length < data.total && (
            <div className="adm-users-more">
              <button type="button" className="btn btn-sm" disabled={more} onClick={loadMore}>
                {more ? t('Chargement…') : t('Afficher plus ({n} restants)', { n: data.total - data.items.length })}
              </button>
            </div>
          )}
        </section>
      )}
      {current && <UserSheet u={current} features={features} onChange={putUser} onClose={() => setOpen(null)} />}
    </>
  )
}

/** Réglage global de chaque fonctionnalité. */
function Features({ features, onChange, onReload }: { features: AdminFeature[]; onChange: (f: AdminFeature) => void; onReload: () => void }) {
  const run = useAdmin()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const pick = async (f: AdminFeature, c: GlobalChoice) => {
    if (c === globalChoiceOf(f)) return
    if (c !== 'auto' && !await confirmDialog({
      message: c === 'on'
        ? t('Activer « {name} » pour tout le monde ? Les exceptions restent.', { name: f.label })
        : t('Désactiver « {name} » pour tout le monde ? Les exceptions restent.', { name: f.label }),
      confirmLabel: c === 'on' ? t('Activer pour tous') : t('Désactiver pour tous'), cancelLabel: t('Annuler'), danger: c === 'off',
    })) return
    setBusy(f.key); setErr('')
    try { onChange(await run(() => setFeatureDefault(f.key, enabledOf(c)))); onReload() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  return (
    <section className="card card-flush" aria-labelledby="feat-head">
      <h2 id="feat-head" className="adm-cat-head">{t('Fonctionnalités')}<span className="adm-count">{features.length}</span></h2>
      {err && <div style={{ padding: '0 16px 8px' }}><Msg kind="err">{err}</Msg></div>}
      {features.map(f => (
        <div key={f.key} className={`adm-notif${f.default != null ? ' modified' : ''}`}>
          <div className="adm-notif-text">
            <span className="row" style={{ gap: 8 }}>
              <span className="strong">{f.label}</span>
              {f.env_forced && <Pill tone="warn" dot title={t('Interrupteur de secours du serveur')}>{t('Ouverte à tous par le serveur')}</Pill>}
            </span>
            <details className="adm-feat-info">
              <summary className="tiny muted"><Icon name="info" size={14} />{t('Détails')}</summary>
              <span className="small">{f.description}</span>
              <span className="small muted">{t('Automatique : {rule}', { rule: f.auto })}</span>
            </details>
            {(f.users_on > 0 || f.users_off > 0) && (
              <span className="tiny muted">{t('Exceptions : {on} activées, {off} désactivées', { on: f.users_on, off: f.users_off })}</span>
            )}
          </div>
          <div className="adm-notif-pick">
            <Seg label={t('Réglage de « {name} »', { name: f.label })} value={globalChoiceOf(f)}
                 onChange={c => { if (!busy) pick(f, c) }}
                 options={[['auto', t('Auto')], ['on', t('Activé pour tous')], ['off', t('Désactivé pour tous')]]} />
          </div>
        </div>
      ))}
    </section>
  )
}

function Avatar({ u, size = 40 }: { u: AdminUser; size?: number }) {
  if (u.avatar_url) return <img className="adm-avatar" src={u.avatar_url} alt="" width={size} height={size} style={{ width: size, height: size, objectFit: 'cover' }} />
  return <span className="adm-avatar" aria-hidden="true" style={{ width: size, height: size }}>{(u.name || u.email || '?').trim().charAt(0).toUpperCase()}</span>
}

function Badges({ u }: { u: AdminUser }) {
  const b = badgesOf(u)
  if (!b.length) return null
  return <span className="row" style={{ gap: 4 }}>{b.map(x => <Pill key={x.label} tone={x.tone}>{t(x.label)}</Pill>)}</span>
}

/** Carte d'une personne (téléphone et tablette). */
function UserCard({ u, features, onOpen }: { u: AdminUser; features: AdminFeature[]; onOpen: () => void }) {
  const on = features.filter(f => u.features[f.key]?.on)
  return (
    <button type="button" className="adm-user-card" onClick={onOpen}>
      <Avatar u={u} />
      <span className="adm-user-main">
        <span className="strong ellipsis">{u.name || u.email}</span>
        <span className="small muted ellipsis">{u.email}</span>
        <Badges u={u} />
        {on.length > 0 && (
          <span className="adm-user-feats">
            {on.map(f => (
              <span key={f.key} className={`adm-feat-chip${u.features[f.key]?.source === 'user' ? ' own' : ''}`}
                    title={u.features[f.key]?.source === 'user' ? t('Exception') : undefined}>{f.label}</span>
            ))}
          </span>
        )}
      </span>
      <Icon name="right" size={16} />
    </button>
  )
}

/** Tableau (grand écran) : une colonne par fonctionnalité. */
function UsersTable({ users, features, onOpen }: { users: AdminUser[]; features: AdminFeature[]; onOpen: (id: number) => void }) {
  return (
    <div className="adm-users-table">
      <table>
        <thead>
          <tr>
            <th scope="col">{t('Personne')}</th>
            {features.map(f => <th key={f.key} scope="col">{f.label}</th>)}
            <th scope="col">{t('Inscription')}</th>
            <th scope="col">{t('Dernière connexion')}</th>
          </tr>
        </thead>
        <tbody>
          {users.map(u => (
            <tr key={u.id} onClick={() => onOpen(u.id)}>
              <td>
                <button type="button" className="adm-user-cell" onClick={e => { e.stopPropagation(); onOpen(u.id) }}>
                  <Avatar u={u} size={32} />
                  <span className="col" style={{ gap: 2, minWidth: 0 }}>
                    <span className="strong ellipsis">{u.name || u.email}</span>
                    <span className="tiny muted ellipsis">{u.email}</span>
                  </span>
                </button>
                <Badges u={u} />
              </td>
              {features.map(f => {
                const s = u.features[f.key]
                return (
                  <td key={f.key}>
                    {s ? (
                      <span className="col" style={{ gap: 2 }}>
                        <Pill tone={s.on ? 'ok' : 'muted'} dot>{s.on ? t('Oui') : t('Non')}</Pill>
                        <span className={`tiny${s.source === 'user' ? '' : ' muted'}`}>{t(SOURCE_LABEL[s.source])}</span>
                      </span>
                    ) : '—'}
                  </td>
                )
              })}
              <td className="small muted">{fmtDateTime(u.created_at)}</td>
              <td className="small muted">{u.last_login ? fmtDateTime(u.last_login) : t('Jamais')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Fiche d'une personne : accès bêta et exceptions par fonctionnalité. */
function UserSheet({ u, features, onChange, onClose }: { u: AdminUser; features: AdminFeature[]; onChange: (u: AdminUser) => void; onClose: () => void }) {
  const run = useAdmin()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [mail, setMail] = useState(true)

  const reread = async () => {
    const d = await run(() => getAdminUsers({ q: u.email }))
    const fresh = d.items.find(x => x.id === u.id)
    if (fresh) onChange(fresh)
  }
  const access = async (give: boolean) => {
    if (!give && !await confirmDialog({
      message: t('Retirer l’accès bêta de {name} ? La personne retourne sur la liste d’attente.', { name: u.name || u.email }),
      confirmLabel: t('Retirer'), cancelLabel: t('Annuler'), danger: true,
    })) return
    setBusy(true); setErr('')
    try { await run(() => setBetaAccess(u.id, give ? 'beta' : null, give && mail)); await reread() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const choose = async (f: AdminFeature, c: Choice) => {
    if (c === choiceOf(u.features[f.key])) return
    const before = u
    onChange(withChoice(u, f.key, c, f))
    setErr('')
    try { onChange(await run(() => setUserFeature(u.id, f.key, enabledOf(c)))) }
    catch (e) { onChange(before); setErr(errorText(e)) }
  }
  const saveNote = async (f: AdminFeature, note: string) => {
    const s = u.features[f.key]
    if (!s || s.override == null || (s.note || '') === note.trim()) return
    try { onChange(await run(() => setUserFeature(u.id, f.key, s.override, note.trim() || null))) }
    catch (e) { setErr(errorText(e)) }
  }

  return (
    <Sheet title={u.name || u.email} onClose={onClose} className="adm-user-sheet">
      <div className="adm-person-head">
        <Avatar u={u} size={48} />
        <span className="col" style={{ gap: 4, minWidth: 0, flex: 1 }}>
          <span className="small ellipsis">{u.email}</span>
          <Badges u={u} />
        </span>
      </div>
      <dl className="adm-user-facts">
        <div><dt>{t('Inscription')}</dt><dd>{fmtDateTime(u.created_at)}</dd></div>
        <div><dt>{t('Dernière connexion')}</dt><dd>{u.last_login ? fmtDateTime(u.last_login) : t('Jamais')}</dd></div>
        {overridesOf(u) > 0 && <div><dt>{t('Exceptions')}</dt><dd>{overridesOf(u)}</dd></div>}
      </dl>
      {err && <Msg kind="err">{err}</Msg>}

      <section className="col" style={{ gap: 8 }} aria-labelledby="us-access">
        <h3 id="us-access" className="adm-sheet-h">{t('Accès bêta')}</h3>
        {u.is_staff ? <span className="small muted">{t('Accès direct (équipe).')}</span>
          : u.cm_access === 'actif' ? <span className="small muted">{t('Compte actif, inscrit avant la liste d’attente.')}</span>
          : u.cm_access === 'beta' ? (
            <div className="row" style={{ gap: 10, justifyContent: 'space-between' }}>
              <Pill tone="ok" dot>{t('Accès bêta donné')}</Pill>
              <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={() => access(false)}>{t('Retirer')}</button>
            </div>
          ) : (
            <div className="col" style={{ gap: 8 }}>
              <span className="small muted">{u.access === 'waitlist' ? t('Sur la liste d’attente.') : t('Pas d’accès bêta (cm est ouvert à tous).')}</span>
              <label className="row-nw small" style={{ gap: 8 }}>
                <input type="checkbox" checked={mail} onChange={e => setMail(e.target.checked)} />{t('Prévenir par e-mail')}
              </label>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => access(true)}>{t('Donner l’accès bêta')}</button>
            </div>
          )}
      </section>

      {features.length > 0 && (
        <section className="col" style={{ gap: 12 }} aria-labelledby="us-feats">
          <h3 id="us-feats" className="adm-sheet-h">{t('Fonctionnalités')}</h3>
          {features.map(f => {
            const s = u.features[f.key]
            const c = choiceOf(s)
            return (
              <div key={f.key} className="adm-user-feat">
                <span className="row" style={{ gap: 8, justifyContent: 'space-between' }}>
                  <span className="strong">{f.label}</span>
                  {s && <Pill tone={s.on ? 'ok' : 'muted'} dot>{s.on ? t('Oui') : t('Non')}</Pill>}
                </span>
                <Seg label={t('Réglage de « {name} »', { name: f.label })} value={c} onChange={v => choose(f, v)}
                     options={[['default', t(defaultLabel(s))], ['on', t('Activé')], ['off', t('Désactivé')]]} />
                {f.env_forced && <span className="tiny muted">{t('Ouverte à tous par le serveur : le choix s’appliquera quand l’interrupteur sera coupé.')}</span>}
                {c !== 'default' && (
                  <input key={`${f.key}-${s?.note ?? ''}`} type="text" className="input" maxLength={300} defaultValue={s?.note || ''}
                         placeholder={t('Note (facultative)')} aria-label={t('Note pour « {name} »', { name: f.label })}
                         onBlur={e => saveNote(f, e.target.value)} />
                )}
              </div>
            )
          })}
        </section>
      )}
    </Sheet>
  )
}
