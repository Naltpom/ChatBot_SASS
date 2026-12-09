// Administration → profil d'une personne (/admin/utilisateurs/<id>) : adhésion à CM et rôle, une carte par app
// (accès activé ou refusé, puis ses fonctionnalités en Activée / Par défaut / Désactivée avec leur source), comptes
// connectés et quotas par nature (règle personnelle ; vide = règle globale). Le retour ramène à la page d'où l'on
// vient (liste des personnes ou quotas), filtres compris, passée dans l'état de la navigation.
// API : GET /api/cm/admin/users/{id}, PUT …/features/{key}, PUT …/membership, PUT …/quotas
// (api/src/routers/cm_admin.py) ; accès avec e-mail de bienvenue : POST /api/cm/launch/admin/{id}/access.
import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { PLATFORM_LABEL, setBetaAccess } from '../../api'
import {
  getUserProfile, setUserFeature, setUserMembership, setUserQuotas,
  type AdminProfile, type AdminUser, type ProfileApp, type ProfileFeature, type QuotaAccount,
} from '../../api/admin'
import { KIND_LABEL } from '../../compose-kinds'
import { confirmDialog } from '../../components/confirm'
import { PlatformLogo } from '../../components/PlatformLogo'
import { Icon, Msg, Skeleton } from '../../components/ui'
import { fmtAgo, fmtDateTime } from '../../format'
import { t } from '../../i18n'
import { useSession } from '../../session'
import { Pill, Progress, errorText, useAdmin } from './shared'
import { AppPills, Avatar, StatusPill, roleText } from './Users'
import {
  APP_LABEL, appsOf, backOf, choiceOf, enabledOf, memberActions, personalDraft, quotaKey, quotaSourceText, quotaText,
  quotaTone, roleOf, rulesDiff, sourceText, statusOf, type Choice, type MemberAction,
} from './users-logic'
import type { PostKind } from '../../api'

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

  useEffect(() => {
    let alive = true
    run(() => getUserProfile(id)).then(d => { if (alive) { setP(d); setErr('') } }).catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [id, run])

  const reload = async () => setP(await run(() => getUserProfile(id)))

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
              {p.apps.map(a => <AppCard key={a.app} userId={p.id} app={a} onDone={reload} />)}
            </div>
          </section>
          <Quotas p={p} onSaved={setP} />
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
  return (
    <li className="adm-pf-feat" aria-busy={busy || undefined}>
      <span className="adm-pf-feat-top">
        <span className="strong">{f.label}</span>
        <span className={`adm-pf-state${f.on ? ' on' : ''}`}>{t(f.on ? 'Activée' : 'Désactivée')}</span>
      </span>
      <span className="tiny muted">{src(f)}</span>
      <div className="adm-tri" role="group" aria-label={f.label}>
        {CHOICES.map(([v, l]) => (
          <button key={v} type="button" aria-pressed={c === v} disabled={disabled} onClick={() => onPick(v)}>{t(l)}</button>
        ))}
      </div>
      {c !== 'default' && (
        <input key={`${f.key}-${f.note ?? ''}`} type="text" className="input adm-pf-note" maxLength={300} defaultValue={f.note || ''}
               placeholder={t('Note (facultative)')} aria-label={t('Note pour « {name} »', { name: f.label })}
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
      {p.quota_exempt && <Msg kind="info">{t('Exemptée des règles globales (admin de CM) : seules ses règles personnelles s’appliquent.')}</Msg>}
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
