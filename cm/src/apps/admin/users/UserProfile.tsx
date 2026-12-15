// Administration → profil d'une personne (/admin/utilisateurs/<id>) : en-tête (identité, adhésion à CM, rôle), bande
// de quatre chiffres, onglets Apps (UserApps.tsx), Réseaux (UserNetworks.tsx), Quotas (UserQuotas.tsx) et Stockage
// (UserStorage.tsx). Onglet dans l'adresse (`?onglet=`) ; panneaux montés et cachés,
// un brouillon survit au changement d'onglet. Le retour (liste des personnes ou quotas, filtres compris) vient de
// l'état de la navigation.
// « MCP disponible » (allumé à l'activation du compte, sauf si un admin l'a éteint) : allumé, les onglets Apps et Réseaux
// montrent le réglage MCP de chaque ligne.
// API : GET /api/cm/admin/users/{id} et …/platforms, PUT …/membership et …/mcp (api/src/cm/apps/admin/admin/router.py) ;
// accès avec e-mail de bienvenue : POST /api/cm/launch/admin/{id}/access.
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { setBetaAccess } from '../api'
import { type AdminProfile, type AdminUser } from '../../../lib/admin-public-api'
import { getUserNetworks, getUserProfile, setUserMcp, setUserMembership } from '../api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Skeleton } from '../../../ui/ui'
import { fmtAgo, fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import {
  PROFILE_TABS, appsExceptionCount, appsOpenCount, networksOpenCount, parseProfileTab, personalRuleCount, profileTabSummary, type OpenCount,
  type ProfileTab,
} from '../../../core/apps/admin/users/admin-profile.ts'
import { sortAdminNetworks, type AdminNetwork } from '../../../core/socle/network-admin.ts'
import '../../../ui/notifications.css'
import { Pill, errorText, useAdmin } from '../shared'
import { size } from './StorageCard'
import { Avatar, StatusPill, roleText } from './Users'
import { backOf, memberActions, roleOf, statusOf, type MemberAction } from './users-logic'
import { UserApps } from './UserApps'
import { UserNetworks } from './UserNetworks'
import { UserQuotas } from './UserQuotas'
import { UserStorage, useUserStorage, type UserStorageData } from './UserStorage'

/** Confirmation de chaque action sur l'adhésion (« Donner l'accès » : sans question). */
const CONFIRM: Record<Exclude<MemberAction, 'give'>, { message: string; label: string; danger: boolean }> = {
  waitlist: { message: 'Remettre {name} sur la liste d’attente ? La personne n’a plus accès à CM.', label: 'Remettre en liste d’attente', danger: true },
  block: { message: 'Refuser l’accès à CM de {name} ?', label: 'Refuser', danger: true },
  admin: { message: 'Nommer {name} admin de CM ? La personne aura accès à l’administration de CM (pas à celle de chapote.fr).', label: 'Nommer admin de CM', danger: false },
  unadmin: { message: 'Retirer le rôle admin de CM à {name} ?', label: 'Retirer le rôle admin', danger: true },
}
/** Libellé complet de chaque onglet, puis sa forme courte sur téléphone. */
const TAB_LABEL: Record<ProfileTab, [string, string]> = {
  apps: ['Apps et fonctionnalités', 'Apps'], reseaux: ['Réseaux et natures', 'Réseaux'], quotas: ['Quotas', 'Quotas'], stockage: ['Stockage', 'Stockage'],
}

const ratio = (c: OpenCount) => t('{open} / {total}', { open: c.open, total: c.total })

export default function UserProfile() {
  const run = useAdmin()
  const id = Number(useParams().id)
  const { state } = useLocation()
  const back = backOf(state)
  const [params, setParams] = useSearchParams()
  const tab = parseProfileTab(params.get('onglet'))
  const [p, setP] = useState<AdminProfile | null>(null)
  const [err, setErr] = useState('')
  const [nets, setNets] = useState<AdminNetwork[] | null>(null)
  const [netsErr, setNetsErr] = useState('')
  const storage = useUserStorage(id, p?.email)
  // Seule la dernière demande des réseaux s'applique : la réponse tardive d'une demande dépassée (autre personne, page
  // quittée) est ignorée.
  const netsReq = useRef(0)
  const fetchNets = useCallback(() => {
    const req = ++netsReq.current
    return run(() => getUserNetworks(id)).then(sortAdminNetworks)
      .then(n => { if (req === netsReq.current) { setNets(n); setNetsErr('') } })
      .catch(e => { if (req === netsReq.current) setNetsErr(errorText(e)) })
  }, [id, run])

  useEffect(() => {
    let alive = true
    run(() => getUserProfile(id)).then(d => { if (alive) { setP(d); setErr('') } }).catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [id, run])
  useEffect(() => {
    fetchNets()
    const reqs = netsReq
    return () => { reqs.current++ }
  }, [fetchNets])

  const reload = async () => setP(await run(() => getUserProfile(id)))
  // Un réglage de réseau ou de nature change aussi le profil (exceptions) et les natures acceptées de chaque réseau ;
  // l'échec des réseaux reste dans leurs onglets.
  const reloadAll = async () => { await reload(); await fetchNets() }
  // Remplacer l'entrée d'historique et garder l'état de la navigation : le retour reste celui d'origine.
  const pick = (next: ProfileTab) => setParams(cur => {
    const q = new URLSearchParams(cur)
    if (next === 'apps') q.delete('onglet'); else q.set('onglet', next)
    return q
  }, { replace: true, state })

  const summaryData = {
    exceptions: p ? appsExceptionCount(p.apps) : 0,
    networks: nets ? networksOpenCount(nets) : null,
    rules: p ? personalRuleCount(p.quota_rules) : 0,
    storage: !storage.eff ? null : !storage.eff.bytes ? 'unlimited' as const : storage.percent,
  }
  const summary = (k: ProfileTab) => { const s = profileTabSummary(k, summaryData); return s ? t(...s) : '' }
  const mcpOn = p?.mcp?.enabled === true
  const netsState = netsErr ? (
    <div className="col" style={{ gap: 8 }}>
      <Msg kind="err">{netsErr}</Msg>
      <button type="button" className="btn adm-pf-retry" onClick={() => { setNetsErr(''); fetchNets() }}>{t('Réessayer')}</button>
    </div>
  ) : !nets ? <Skeleton h={120} n={2} /> : null

  return (
    <div className="col adm-profile" style={{ gap: 14 }}>
      <Link to={back} className="adm-back">
        <Icon name="left" size={16} />{back.startsWith('/admin/quotas') ? t('Quotas') : t('Personnes')}
      </Link>
      {err && <Msg kind="err">{err}</Msg>}
      {!p && !err && <Skeleton h={160} n={3} />}
      {p && (
        <>
          <Head p={p} onRow={row => setP(cur => cur && { ...cur, ...row, accounts: cur.accounts })} onReload={reload}>
            <McpAccessRow p={p} onSaved={setP} />
            <Band p={p} nets={nets} storage={storage} />
            <Tabs tab={tab} summary={summary} onPick={pick} />
          </Head>
          <Panel k="apps" tab={tab}><UserApps userId={p.id} apps={p.apps} mcp={mcpOn} onDone={reload} /></Panel>
          <Panel k="reseaux" tab={tab}>
            <UserNetworks userId={p.id} apps={p.apps} networks={nets} mcp={mcpOn} fallback={netsState} onChanged={reloadAll} />
          </Panel>
          <Panel k="quotas" tab={tab}>
            <UserQuotas p={p} networks={nets} fallback={netsState} onSaved={next => { setP(next); fetchNets() }} />
          </Panel>
          <Panel k="stockage" tab={tab}><UserStorage userId={p.id} name={p.name || p.email} data={storage} /></Panel>
        </>
      )}
    </div>
  )
}

function Panel({ k, tab, children }: { k: ProfileTab; tab: ProfileTab; children: ReactNode }) {
  return (
    <section role="tabpanel" id={`pf-panel-${k}`} aria-labelledby={`pf-tab-${k}`} hidden={tab !== k} className="adm-pf-panel">
      {children}
    </section>
  )
}

/** Interrupteur « MCP disponible » et date de son dernier changement ; le serveur rend le profil entier, exceptions
 *  MCP gardées comprises. Serveur sans canal mcp : rien. */
function McpAccessRow({ p, onSaved }: { p: AdminProfile; onSaved: (next: AdminProfile) => void }) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (!p.mcp) return null
  const on = p.mcp.enabled
  const flip = async (next: boolean) => {
    setBusy(true); setErr('')
    try { onSaved(await run(() => setUserMcp(p.id, next))) } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 6 }}>
      <label className="row-nw" style={{ gap: 10 }}>
        <input type="checkbox" role="switch" className="nt-switch" checked={on} disabled={busy} onChange={e => flip(e.target.checked)} />
        <span className="col" style={{ gap: 2 }}>
          <span className="strong">{t('MCP disponible')}</span>
          <span className="tiny muted">
            {on ? t('Assistants IA permis : chaque réglage des onglets Apps et Réseaux a son réglage MCP.') : t('Éteint : aucun assistant IA ne peut agir pour cette personne.')}
            {p.mcp.updated_at && ` ${t('Modifié le {date}', { date: fmtDateTime(p.mcp.updated_at) })}`}
          </span>
        </span>
      </label>
      {err && <Msg kind="err">{err}</Msg>}
    </div>
  )
}

/** Quatre chiffres : apps ouvertes, réseaux ouverts, comptes connectés, stockage. */
function Band({ p, nets, storage: { used, eff, percent } }: { p: AdminProfile; nets: AdminNetwork[] | null; storage: UserStorageData }) {
  const items: [string, string][] = [
    ['Apps ouvertes', ratio(appsOpenCount(p.apps))],
    ['Réseaux ouverts', nets ? ratio(networksOpenCount(nets)) : '—'],
    ['Comptes connectés', String(p.accounts.length)],
    ['Stockage', used == null || !eff ? '—' : eff.bytes
      ? t('{used} / {quota} · {percent} %', { used: size(used), quota: size(eff.bytes), percent: percent ?? 0 })
      : t('{used} · sans limite', { used: size(used) })],
  ]
  return (
    <dl className="adm-pf-band">
      {items.map(([label, value]) => <div key={label}><dt className="tiny muted">{t(label)}</dt><dd>{value}</dd></div>)}
    </dl>
  )
}

/** Onglets au clavier : flèches gauche et droite (en boucle), Début, Fin ; le focus suit l'onglet choisi. */
function Tabs({ tab, summary, onPick }: { tab: ProfileTab; summary: (k: ProfileTab) => string; onPick: (k: ProfileTab) => void }) {
  const refs = useRef<Partial<Record<ProfileTab, HTMLButtonElement | null>>>({})
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = PROFILE_TABS.indexOf(tab), n = PROFILE_TABS.length
    const j = e.key === 'ArrowRight' ? (i + 1) % n : e.key === 'ArrowLeft' ? (i + n - 1) % n : e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : -1
    if (j < 0) return
    e.preventDefault()
    onPick(PROFILE_TABS[j])
    refs.current[PROFILE_TABS[j]]?.focus()
  }
  return (
    <div className="adm-pf-tabs" role="tablist" aria-label={t('Sections du profil')} onKeyDown={onKey}>
      {PROFILE_TABS.map(k => (
        <button key={k} ref={el => { refs.current[k] = el }} type="button" role="tab" id={`pf-tab-${k}`} aria-controls={`pf-panel-${k}`}
                aria-selected={tab === k} tabIndex={tab === k ? 0 : -1} onClick={() => onPick(k)}>
          <span className="adm-pf-tab-long">{t(TAB_LABEL[k][0])}</span><span className="adm-pf-tab-short">{t(TAB_LABEL[k][1])}</span>
          {summary(k) && <span className="adm-pf-tab-n">{summary(k)}</span>}
        </button>
      ))}
    </div>
  )
}

/** En-tête : identité, statut, rôle, exceptions, actions d'adhésion et de rôle ; `children` : bande et onglets. */
function Head({ p: profile, onRow, onReload, children }: {
  p: AdminProfile; onRow: (u: AdminUser) => void; onReload: () => Promise<void>; children: ReactNode
}) {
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
        <Avatar u={p} size={48} />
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
      {children}
    </section>
  )
}
