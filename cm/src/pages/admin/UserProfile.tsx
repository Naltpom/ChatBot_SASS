// Administration → profil d'une personne (/admin/utilisateurs/<id>) : adhésion à CM et rôle, une carte par app
// (accès activé ou refusé, puis ses fonctionnalités en Activée / Par défaut / Désactivée avec leur source), ses réseaux
// (UserNetworks.tsx : accès, natures et quotas de chaque réseau, réglés là plutôt que dans la carte de l'app), comptes
// connectés et quotas par nature (règle personnelle ; vide = règle globale), puis son stockage des médias (espace
// occupé, quota effectif, exception au quota par défaut, courbe par jour). Le retour ramène à la page d'où l'on
// vient (liste des personnes ou quotas), filtres compris, passée dans l'état de la navigation.
// API : GET /api/cm/admin/users/{id}, PUT …/features/{key}, PUT …/membership, PUT …/quotas
// (api/src/routers/cm_admin.py) ; accès avec e-mail de bienvenue : POST /api/cm/launch/admin/{id}/access ; stockage :
// api/src/routers/cm_admin_storage.py.
import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { PLATFORM_LABEL, setBetaAccess } from '../../api'
import {
  deleteStorageQuota, getStorageOverview, getStorageQuotas, getUserNetworks, getUserProfile, setStorageQuota, setUserFeature, setUserMembership,
  setUserQuotas, type AdminProfile, type AdminUser, type ProfileApp, type ProfileFeature, type QuotaAccount,
} from '../../api/admin'
import { KIND_LABEL } from '../../compose-kinds'
import { confirmDialog } from '../../components/confirm'
import { PlatformLogo } from '../../components/PlatformLogo'
import { Icon, Msg, Skeleton } from '../../components/ui'
import { fmtAgo, fmtDateTime } from '../../format'
import { getLang, t } from '../../i18n'
import { useSession } from '../../session'
import { effectiveQuota, gbInput, lastTotal, parseGb, storageTone, usedPercent } from '../../core/storage.ts'
import type { AdminStorageQuota } from '../../core/types.ts'
import { Pill, Progress, errorText, useAdmin } from './shared'
import { StorageCurve, confirmStorageQuota, quotaSize, size, useStorageSeries } from './StorageCard'
import { AppPills, Avatar, StatusPill, roleText } from './Users'
import {
  APP_LABEL, appsOf, backOf, choiceOf, enabledOf, featureLabel, memberActions, personalDraft, quotaKey, quotaSourceText,
  quotaText, quotaTone, roleOf, rulesDiff, sourceText, statusOf, type Choice, type MemberAction,
} from './users-logic'
import type { PostKind } from '../../api'
import { isNetworkFeatureKey, sortAdminNetworks, type AdminNetwork } from '../../core/network-admin.ts'
import { UserNetworks } from './UserNetworks'

/** Confirmation de chaque action sur l'adhésion (« Donner l'accès » : sans question). */
const CONFIRM: Record<Exclude<MemberAction, 'give'>, { message: string; label: string; danger: boolean }> = {
  waitlist: { message: 'Remettre {name} sur la liste d’attente ? La personne n’a plus accès à CM.', label: 'Remettre en liste d’attente', danger: true },
  block: { message: 'Refuser l’accès à CM de {name} ?', label: 'Refuser', danger: true },
  admin: { message: 'Nommer {name} admin de CM ? La personne aura accès à l’administration de CM (pas à celle de chapote.fr).', label: 'Nommer admin de CM', danger: false },
  unadmin: { message: 'Retirer le rôle admin de CM à {name} ?', label: 'Retirer le rôle admin', danger: true },
}

const kindLabel = (k: string) => t(KIND_LABEL[k as PostKind] || k)

export default function UserProfile() {
  const run = useAdmin()
  const id = Number(useParams().id)
  const { state } = useLocation()
  const back = backOf(state)
  const [p, setP] = useState<AdminProfile | null>(null)
  const [err, setErr] = useState('')
  // Réseaux de la personne ; null : API sans cette section, natures restées dans la carte de leur app.
  const [nets, setNets] = useState<AdminNetwork[] | null>(null)
  const [quotaRev, setQuotaRev] = useState(0)
  const loadNets = () => run(() => getUserNetworks(id)).then(sortAdminNetworks).catch(() => null)

  useEffect(() => {
    let alive = true
    run(() => getUserProfile(id)).then(d => { if (alive) { setP(d); setErr('') } }).catch(e => { if (alive) setErr(errorText(e)) })
    run(() => getUserNetworks(id)).then(sortAdminNetworks).catch(() => null).then(n => { if (alive) setNets(n) })
    return () => { alive = false }
  }, [id, run])

  const reload = async () => setP(await run(() => getUserProfile(id)))
  // Un réglage de réseau change aussi les natures et les règles personnelles montrées plus bas.
  const reloadNets = async () => {
    const [profile, n] = await Promise.all([run(() => getUserProfile(id)), loadNets()])
    setP(profile); setNets(n); setQuotaRev(r => r + 1)
  }
  const apps = p && nets ? p.apps.map(a => ({ ...a, features: a.features.filter(f => !isNetworkFeatureKey(f.key)) })) : p?.apps ?? []

  return (
    <div className="col adm-profile" style={{ gap: 18 }}>
      <Link to={back} className="adm-back">
        <Icon name="left" size={16} />{back.startsWith('/admin/quotas') ? t('Quotas') : t('Personnes')}
      </Link>
      {err && <Msg kind="err">{err}</Msg>}
      {!p && !err && <Skeleton h={160} n={3} />}
      {p && (
        <>
          <Head p={p} onRow={row => setP(cur => cur && { ...cur, ...row, accounts: cur.accounts })} onReload={reload} />
          <section className="col" style={{ gap: 12 }} aria-labelledby="pf-apps">
            <div className="adm-pf-intro">
              <h2 id="pf-apps">{t('Apps et fonctionnalités')}</h2>
              <p className="small muted">{t('« Par défaut » suit le réglage global ; la source du réglage s’affiche sous chaque ligne.')}</p>
            </div>
            <div className="adm-pf-apps">
              {apps.map(a => <AppCard key={a.app} userId={p.id} app={a} onDone={reload} />)}
            </div>
          </section>
          {nets && nets.length > 0 && <UserNetworks userId={p.id} networks={nets} onChanged={reloadNets} />}
          <Quotas key={quotaRev} p={p} onSaved={next => { setP(next); loadNets().then(setNets) }} />
          <UserStorage p={p} />
        </>
      )}
    </div>
  )
}

/** En-tête : identité, statut, rôle, exceptions, et les actions d'adhésion et de rôle. */
function Head({ p: profile, onRow, onReload }: { p: AdminProfile; onRow: (u: AdminUser) => void; onReload: () => Promise<void> }) {
  const p: AdminUser = { ...profile, accounts: { count: profile.accounts.length, platforms: [] } }
  const run = useAdmin()
  const { me } = useSession()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [mail, setMail] = useState(true)
  const acts = memberActions(p, me?.id)
  const role = roleOf(p)
  const st = statusOf(p)
  const self = me?.id === p.id
  const n = p.overrides ?? 0

  // Donner l'accès avec l'e-mail de bienvenue : route de la bêta (adhésion active aussi) ; sinon l'adhésion seule.
  const act = async (a: MemberAction) => {
    if (a !== 'give') {
      const c = CONFIRM[a]
      if (!await confirmDialog({ message: t(c.message, { name: p.name || p.email }), confirmLabel: t(c.label), cancelLabel: t('Annuler'), danger: c.danger })) return
    }
    setBusy(true); setErr('')
    try {
      if (a === 'give' && mail) { await run(() => setBetaAccess(p.id, 'beta', true)); await onReload() }
      else onRow(await run(() => setUserMembership(p.id,
        a === 'admin' ? { role: 'admin' } : a === 'unadmin' ? { role: 'member' }
          : { status: a === 'give' ? 'active' : a === 'waitlist' ? 'waitlist' : 'blocked' })))
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const canRole = acts.includes('admin') || acts.includes('unadmin')

  return (
    <section className="card adm-pf-head" aria-labelledby="pf-name">
      <div className="adm-pf-id">
        <Avatar u={p} size={56} />
        <div className="col" style={{ gap: 6, minWidth: 0 }}>
          <h1 id="pf-name" className="adm-pf-name">{p.name || p.email}</h1>
          <span className="small muted">
            {[p.email, t('inscrit le {date}', { date: fmtDateTime(p.created_at) }),
              p.last_login ? t('vu {when}', { when: fmtAgo(p.last_login) }) : t('jamais connecté')].join(' · ')}
          </span>
          <span className="row" style={{ gap: 6 }}>
            <StatusPill u={p} />
            <Pill tone={role === 'admin' ? 'purple' : role === 'service' ? 'info' : 'muted'}>{roleText(p)}</Pill>
            {n > 0 && <Pill tone="warn">{n > 1 ? t('{n} exceptions', { n }) : t('1 exception')}</Pill>}
          </span>
          <AppPills apps={appsOf(p, profile.apps.flatMap(a => a.access ? [{ key: a.access.key, app: a.app, kind: 'access' as const }] : []))} />
        </div>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {p.owner ? (
        <p className="small muted">{t('Propriétaire de la plateforme : admin de chaque app, son accès et son rôle ne se changent pas.')}</p>
      ) : (
        <div className="adm-pf-actions">
          {canRole && (
            <label className="adm-pf-role small">{t('Rôle')}
              <select className="select" value={role} disabled={busy}
                      onChange={e => act(e.target.value === 'admin' ? 'admin' : 'unadmin')}>
                <option value="member">{t('Membre')}</option>
                <option value="admin">{t('Admin de CM')}</option>
              </select>
            </label>
          )}
          {acts.includes('give') && (
            <span className="adm-pf-give">
              <label className="row-nw small" style={{ gap: 8 }}>
                <input type="checkbox" checked={mail} onChange={e => setMail(e.target.checked)} />{t('Prévenir par e-mail')}
              </label>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => act('give')}>{t('Donner l’accès à CM')}</button>
            </span>
          )}
          {acts.includes('waitlist') && <button type="button" className="btn" disabled={busy} onClick={() => act('waitlist')}>{t('Remettre en liste d’attente')}</button>}
          {acts.includes('block') && <button type="button" className="btn btn-danger" disabled={busy} onClick={() => act('block')}>{t('Suspendre l’accès')}</button>}
        </div>
      )}
      {!p.owner && (
        <span className="small muted">
          {role === 'service' ? t('Jeton de service : son rôle ne se change pas ici.')
            : self ? t('Votre propre accès et votre rôle d’admin ne se retirent pas ici.')
            : st === 'active' && p.cm_access === 'actif' ? t('Compte actif, inscrit avant la liste d’attente.')
            : t('Admin de CM : l’administration de CM seulement, pas celle de chapote.fr.')}
        </span>
      )}
    </section>
  )
}

const src = (f: ProfileFeature) => { const [text, vars] = sourceText(f); return t(text, vars) }

/** Carte d'une app : Activer / Refuser (accès), puis ses fonctionnalités si elle est activée. */
function AppCard({ userId, app, onDone }: { userId: number; app: ProfileApp; onDone: () => Promise<void> }) {
  const run = useAdmin()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const name = t(APP_LABEL[app.app])
  const on = app.access ? app.access.on : true

  const put = async (key: string, enabled: boolean | null, note?: string | null) => {
    setBusy(key); setErr('')
    try { await run(() => setUserFeature(userId, key, enabled, note)); await onDone() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const access = app.access

  return (
    <section className="card adm-pf-app" aria-labelledby={`pf-app-${app.app}`}>
      <div className="adm-pf-app-head">
        <div className="col" style={{ gap: 2, minWidth: 0 }}>
          <h3 id={`pf-app-${app.app}`}>{name}</h3>
          {access && <span className="tiny muted">{`${t(on ? 'Activée' : 'Refusée')} · ${src(access)}`}</span>}
        </div>
        {access && (
          <div className="adm-pf-access" role="group" aria-label={t('Accès à {app}', { app: name })}>
            <button type="button" aria-pressed={on} disabled={!!busy} onClick={() => { if (!on) put(access.key, true) }}>{t('Activer')}</button>
            <button type="button" className="deny" aria-pressed={!on} disabled={!!busy} onClick={() => { if (on) put(access.key, false) }}>{t('Refuser')}</button>
          </div>
        )}
      </div>
      {access?.override != null && (
        <button type="button" className="adm-link small" disabled={!!busy} onClick={() => put(access.key, null)}>{t('Revenir au réglage par défaut')}</button>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {on ? (
        <ul className="adm-pf-feats">
          {app.app === 'content' && (
            <li className="adm-pf-feat">
              <span className="adm-pf-feat-top"><span className="strong">{t('Vidéo')}</span><span className="adm-pf-state on">{t('Activée')}</span></span>
              <span className="tiny muted">{t('Toujours permise')}</span>
            </li>
          )}
          {app.features.map(f => (
            <FeatureLine key={f.key} f={f} busy={busy === f.key} disabled={!!busy}
                         onPick={c => { if (c !== choiceOf(f)) put(f.key, enabledOf(c)) }}
                         onNote={note => { if (f.override != null && (f.note || '') !== note.trim()) put(f.key, f.override, note.trim() || null) }} />
          ))}
        </ul>
      ) : (
        <p className="small muted adm-pf-off">{t('App refusée : ses fonctionnalités sont masquées et refusées par l’API.')}</p>
      )}
    </section>
  )
}

const CHOICES: [Choice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]

function FeatureLine({ f, busy, disabled, onPick, onNote }: {
  f: ProfileFeature; busy: boolean; disabled: boolean; onPick: (c: Choice) => void; onNote: (note: string) => void
}) {
  const c = choiceOf(f)
  const name = featureLabel(f, getLang())
  return (
    <li className="adm-pf-feat" aria-busy={busy || undefined}>
      <span className="adm-pf-feat-top">
        <span className="strong">{name}</span>
        <span className={`adm-pf-state${f.on ? ' on' : ''}`}>{t(f.on ? 'Activée' : 'Désactivée')}</span>
      </span>
      <span className="tiny muted">{src(f)}</span>
      <div className="adm-tri" role="group" aria-label={name}>
        {CHOICES.map(([v, l]) => (
          <button key={v} type="button" aria-pressed={c === v} disabled={disabled} onClick={() => onPick(v)}>{t(l)}</button>
        ))}
      </div>
      {c !== 'default' && (
        <input key={`${f.key}-${f.note ?? ''}`} type="text" className="input adm-pf-note" maxLength={300} defaultValue={f.note || ''}
               placeholder={t('Note (facultative)')} aria-label={t('Note pour « {name} »', { name })}
               onBlur={e => onNote(e.target.value)} />
      )}
    </li>
  )
}

/** Comptes connectés et quotas : par nature, utilisé sur 24 h, quota effectif, source et règle personnelle. */
function Quotas({ p, onSaved }: { p: AdminProfile; onSaved: (p: AdminProfile) => void }) {
  const run = useAdmin()
  const [before, setBefore] = useState(() => personalDraft(p.accounts))
  const [draft, setDraft] = useState(before)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const diff = rulesDiff(before, draft)

  const save = async () => {
    if (!diff?.length) return
    setBusy(true); setErr(''); setOk(false)
    try {
      const next = await run(() => setUserQuotas(p.id, diff))
      const fresh = personalDraft(next.accounts)
      setBefore(fresh); setDraft(fresh); setOk(true); onSaved(next)
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }

  return (
    <section className="col" style={{ gap: 12 }} aria-labelledby="pf-quotas">
      <div className="adm-pf-intro">
        <h2 id="pf-quotas">{t('Comptes et quotas')}</h2>
        <p className="small muted">
          {t('Par compte connecté, sur 24 h glissantes. Champ vide = règle globale')} (<Link to="/admin/quotas">{t('Quotas')}</Link>).
        </p>
      </div>
      {p.accounts.length === 0 && <p className="small muted">{t('Aucun compte connecté.')}</p>}
      {p.accounts.map(a => (
        <AccountQuotas key={`${a.platform}-${a.id}`} a={a} draft={draft}
                       onChange={(k, v) => { setOk(false); setDraft(d => ({ ...d, [k]: v })) }} />
      ))}
      {err && <Msg kind="err">{err}</Msg>}
      {diff === null && <Msg kind="err">{t('Une règle doit être un nombre entier positif, ou vide.')}</Msg>}
      {ok && <Msg kind="ok">{t('Quotas enregistrés.')}</Msg>}
      {p.accounts.length > 0 && (
        <div className="adm-pf-save">
          <button type="button" className="btn btn-primary" disabled={busy || !diff?.length} onClick={save}>
            {busy ? t('Enregistrement…') : t('Enregistrer les quotas')}
          </button>
        </div>
      )}
    </section>
  )
}

function AccountQuotas({ a, draft, onChange }: { a: QuotaAccount; draft: Record<string, string>; onChange: (key: string, v: string) => void }) {
  return (
    <section className="card card-flush adm-pf-acc" aria-label={`${a.name} · ${PLATFORM_LABEL[a.platform] || a.platform}`}>
      <div className="adm-pf-acc-head">
        <PlatformLogo platform={a.platform} size={20} />
        <span className="strong ellipsis">{a.name}</span>
        <span className="small muted">{PLATFORM_LABEL[a.platform] || a.platform}</span>
      </div>
      <div className="adm-pf-qhead" aria-hidden="true">
        <span>{t('Nature')}</span><span>{t('Utilisé (24 h)')}</span><span>{t('Quota effectif')}</span><span>{t('Règle personnelle')}</span>
      </div>
      <ul className="adm-pf-qrows">
        {a.kinds.map(k => {
          const [text, vars] = quotaText(k)
          const tone = quotaTone(k)
          const key = quotaKey(a.platform, k.kind)
          return (
            <li key={k.kind} className="adm-pf-q">
              <span className="strong adm-pf-q-kind">{kindLabel(k.kind)}</span>
              <span className="adm-pf-q-used">
                <Progress value={k.limit ? Math.min(k.used, k.limit) : k.limit === 0 ? 1 : 0} max={k.limit || 1}
                          tone={tone} label={t('{kind} : {used} utilisés', { kind: kindLabel(k.kind), used: k.used })} />
                <span className="small">{t(text, vars)}</span>
              </span>
              <span className="adm-pf-q-limit small">
                <span className="strong">{k.limit == null ? t('sans limite') : t('{n} / 24 h', { n: k.limit })}</span>
                <span className="muted"> {t(quotaSourceText(k))}</span>
              </span>
              <label className="adm-pf-q-mine small">
                <span>{t('Règle personnelle')}</span>
                <input type="number" min={0} step={1} inputMode="numeric" className="input" value={draft[key] ?? ''}
                       placeholder={t('globale')} aria-label={t('Règle personnelle : {kind}', { kind: kindLabel(k.kind) })}
                       onChange={e => onChange(key, e.target.value)} />
                <span className="muted">{t('/ 24 h')}</span>
              </label>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** Stockage des médias de la personne (ses tiroirs, ceux de ses équipes compris) : espace occupé, quota effectif,
 *  exception au quota par défaut et courbe par jour. */
function UserStorage({ p }: { p: AdminProfile }) {
  const run = useAdmin()
  const series = useStorageSeries(p.id)
  const [def, setDef] = useState<number | null | undefined>(undefined)
  const [exc, setExc] = useState<AdminStorageQuota | null | undefined>(undefined)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  useEffect(() => {
    let alive = true
    // Pas de route pour une seule personne : la recherche par adresse rend son exception, s'il y en a une.
    Promise.all([run(getStorageOverview), run(() => getStorageQuotas({ q: p.email }))])
      .then(([o, page]) => { if (alive) { setDef(o.default_quota_bytes); setExc(page.items.find(x => x.user_id === p.id) ?? null); setErr('') } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [p.id, p.email, run])

  const used = series.data ? lastTotal(series.data) : null
  const eff = def === undefined || exc === undefined ? null : effectiveQuota(exc, def)
  const percent = used != null && eff ? usedPercent(used, eff.bytes) : null

  return (
    <section className="col" style={{ gap: 12 }} aria-labelledby="pf-storage">
      <div className="adm-pf-intro">
        <h2 id="pf-storage">{t('Stockage des médias')}</h2>
        <p className="small muted">{t('Ses tiroirs, ceux des équipes dont la personne est propriétaire compris. Quota par défaut : page')} <Link to="/admin/quotas">{t('Quotas')}</Link>.</p>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {!eff && !err && <Skeleton h={120} />}
      {eff && (
        <section className="card adm-storage-card" aria-label={t('Espace et quota')}>
          <div className="adm-storage-used">
            <span className="small muted">{t('Espace occupé')}</span>
            <span className="adm-storage-big">
              {used == null ? '—' : eff.bytes
                ? t('{used} sur {ceiling} ({percent} %)', { used: size(used), ceiling: size(eff.bytes), percent: percent ?? 0 })
                : t('{used} · sans limite', { used: size(used) })}
            </span>
            {used != null && eff.bytes ? <Progress value={Math.min(used, eff.bytes)} max={eff.bytes} tone={storageTone(percent)}
                                                   label={t('Espace occupé : {percent} % du quota', { percent: percent ?? 0 })} /> : null}
            <span className="tiny muted">
              {t('Quota effectif : {quota}', { quota: quotaSize(eff.bytes) })} · {eff.source === 'exception' ? t('exception') : t('quota par défaut')}
            </span>
          </div>
          <StorageException key={exc ? 'exc' : 'none'} userId={p.id} exc={exc ?? null} def={def ?? null}
                            onDone={(x, m) => { setExc(x); setOk(m) }} onEdit={() => setOk('')} />
          {ok && <Msg kind="ok">{ok}</Msg>}
        </section>
      )}
      <section className="card adm-storage-card" aria-labelledby="pf-storage-curve">
        <h3 id="pf-storage-curve">{t('Espace occupé par jour')}</h3>
        <StorageCurve {...series} title={t('Espace occupé par jour : {name}', { name: p.name || p.email })} />
      </section>
    </section>
  )
}

/** Exception au quota par défaut : poser, modifier (taille et note) ou retirer. */
function StorageException({ userId, exc, def, onDone, onEdit }: {
  userId: number; exc: AdminStorageQuota | null; def: number | null
  onDone: (x: AdminStorageQuota | null, message: string) => void; onEdit: () => void
}) {
  const run = useAdmin()
  const [draft, setDraft] = useState(() => gbInput(exc?.quota_bytes))
  const [note, setNote] = useState(exc?.note ?? '')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const bytes = parseGb(draft)
  const changed = bytes !== undefined && (!exc || bytes !== exc.quota_bytes || note.trim() !== (exc.note ?? ''))

  const save = async () => {
    if (bytes === undefined || !changed) return
    setBusy(true); setErr('')
    try {
      if (!await confirmStorageQuota(run, effectiveQuota(exc, def).bytes, bytes, userId)) return
      onDone(await run(() => setStorageQuota(userId, bytes, note.trim() || null)), t('Exception enregistrée.'))
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!await confirmDialog({ message: t('Retirer l’exception ? Le quota par défaut ({quota}) s’appliquera.', { quota: quotaSize(def) }),
      confirmLabel: t('Retirer l’exception'), cancelLabel: t('Annuler'), danger: true })) return
    setBusy(true); setErr('')
    try {
      if (!await confirmStorageQuota(run, effectiveQuota(exc, def).bytes, def, userId)) return
      await run(() => deleteStorageQuota(userId)); onDone(null, t('Exception retirée : le quota par défaut s’applique.'))
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }

  return (
    <div className="col" style={{ gap: 10 }}>
      <div className="adm-storage-default">
        <label className="col small" style={{ gap: 6 }}>
          <span className="strong">{exc ? t('Exception au quota') : t('Poser une exception')}</span>
          <span className="adm-storage-gb">
            <input type="text" inputMode="decimal" autoComplete="off" className="input" value={draft} placeholder={t('sans limite')}
                   aria-invalid={bytes === undefined || undefined} aria-describedby="pf-storage-hint"
                   onChange={e => { onEdit(); setDraft(e.target.value) }} />
            <span aria-hidden="true">{t('Go')}</span>
          </span>
        </label>
        <input type="text" className="input adm-pf-note" maxLength={300} value={note} placeholder={t('Note (facultative)')}
               aria-label={t('Note de l’exception')} onChange={e => { onEdit(); setNote(e.target.value) }} />
      </div>
      <p id="pf-storage-hint" className="tiny muted">
        {t('En Go ; vide ou 0 = sans limite. Sans exception, le quota par défaut s’applique ({quota}).', { quota: quotaSize(def) })}
        {exc?.updated_at && ` ${t('Modifiée le {date}', { date: fmtDateTime(exc.updated_at) })}`}
        {exc?.set_by && ` ${t('par {name}', { name: exc.set_by.name || exc.set_by.email })}`}
      </p>
      {bytes === undefined && <Msg kind="err">{t('Saisissez un nombre de Go positif (100 000 au plus), ou laissez vide.')}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-qrules-btns">
        {exc && <button type="button" className="btn btn-danger" disabled={busy} onClick={remove}>{t('Retirer l’exception')}</button>}
        <button type="button" className="btn btn-primary" disabled={busy || !changed} onClick={save}>
          {busy ? t('Enregistrement…') : t('Enregistrer l’exception')}
        </button>
      </div>
    </div>
  )
}
