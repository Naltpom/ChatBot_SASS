// Administration → Utilisateurs (/admin/utilisateurs) : les fonctionnalités de la plateforme (réglage global : règle
// automatique, activée ou désactivée pour tous ; « MCP par défaut » : suit l'app, ouvert ou fermé pour tous) et les
// personnes de CM (un compte Chapote, une adhésion par app : un compte chapote.fr seul n'y est pas). Recherche, filtres
// et tri sont dans l'adresse : le retour du profil (/admin/utilisateurs/<id>, UserProfile.tsx) les retrouve. Les réseaux (fonctionnalités platform_*) ont leur carte :
// ouverts ou fermés pour tous, exceptions par personne dans son profil. Onglets : liste d'attente (/admin/utilisateurs/attente,
// BetaAdmin.tsx) et quotas des comptes (/admin/quotas, Quotas.tsx). Le registre des fonctionnalités vient de l'API.
// API : GET/PUT /api/cm/admin/features[?channel=mcp], GET /api/cm/admin/users (api/src/cm/apps/admin/admin/router.py).
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { type AdminFeature, type AdminUser, type AdminUsers, type AppKey, type UsersFilter, type UsersSort } from '../../../lib/admin-public-api'
import { getAdminFeatures, getAdminUsers, setFeatureDefault, setFeatureMcpDefault } from '../api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { fmtAgo, fmtDateTime } from '../../../lib/format'
import { getLang, t } from '../../../lib/i18n'
import { BetaAdmin } from '../beta'
import { isPlatformFeatureKey } from '../../../core/socle/networks.ts'
import { MCP_DEFAULT_LABEL, mcpDefaultChoice, mcpDefaultConfirm, mcpDefaultValue, type McpDefaultChoice } from '../../../core/socle/mcp-access.ts'
import { AdminHead, Pill, errorText, useAdmin } from '../shared'
import {
  ACTIVITY_APP, ACTIVITY_PLATFORM, APPS, APP_CHIP, APP_LABEL, APP_SHORT, ROLE_LABEL, STATUS_LABEL, STATUS_TONE, appsOf, enabledOf, featureDescription,
  featureLabel, globalChoiceOf, isOnline, parseUsersQuery, roleOf, statusOf, usersQueryString, type GlobalChoice,
} from './users-logic'

type Tab = 'people' | 'waitlist' | 'quotas'
const TAB_PATH: Record<Tab, string> = { people: '/admin/utilisateurs', waitlist: '/admin/utilisateurs/attente', quotas: '/admin/quotas' }

/** Onglets communs aux pages Personnes, Liste d'attente et Quotas. */
export function UsersTabs({ tab }: { tab: Tab }) {
  const nav = useNavigate()
  return (
    <Seg label={t('Vue')} value={tab} onChange={v => nav(TAB_PATH[v])}
         options={[['people', t('Personnes')], ['waitlist', t('Liste d’attente')], ['quotas', t('Quotas')]]} />
  )
}

export default function AdminUsersPage({ tab = 'people' }: { tab?: 'people' | 'waitlist' }) {
  return (
    <div className="col" style={{ gap: 18 }}>
      <AdminHead title={t('Utilisateurs')} />
      <UsersTabs tab={tab} />
      {tab === 'waitlist' ? <BetaAdmin embedded /> : <People />}
    </div>
  )
}

// Statut (un seul filtre côté API, les exceptions comprises) : un clic sur le filtre actif revient aux membres.
const STATUS_CHIPS: [UsersFilter, string][] = [
  ['all', 'Actifs'], ['waitlist', 'En attente'], ['blocked', 'Refusés'], ['admin', 'Admins'], ['beta', 'Bêta'],
  ['override', 'Exceptions'],
]
const SORT_LABEL: Record<UsersSort, string> = { joined: 'Inscription', seen: 'Connexion', name: 'Nom' }

function People() {
  const run = useAdmin()
  const [sp, setSp] = useSearchParams()
  const qy = useMemo(() => parseUsersQuery(sp), [sp])
  const [q, setQ] = useState(qy.q)
  const [data, setData] = useState<AdminUsers | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  const [mcpDefaults, setMcpDefaults] = useState<McpDefaults | null>(null)

  const go = (next: Partial<typeof qy>) => setSp(usersQueryString({ ...qy, ...next }), { replace: true })
  useEffect(() => {
    if (q.trim() === qy.q) return
    const h = window.setTimeout(() => setSp(usersQueryString({ ...qy, q }), { replace: true }), 250)
    return () => window.clearTimeout(h)
  }, [q, qy, setSp])
  useEffect(() => {
    let alive = true
    run(() => getAdminUsers({ ...qy, q: qy.q || undefined }))
      .then(d => { if (alive) { setData(d); setErr('') } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [qy, run])
  useEffect(() => {
    let alive = true
    run(getAdminFeatures).then(d => { if (alive) setMcpDefaults(d.mcp_default ?? null) }).catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [run])

  const loadMore = async () => {
    if (!data) return
    setMore(true)
    try {
      const d = await run(() => getAdminUsers({ ...qy, q: qy.q || undefined, offset: data.items.length }))
      setData({ ...d, items: [...data.items, ...d.items.filter(u => !data.items.some(x => x.id === u.id))] })
    } catch (e) { setErr(errorText(e)) } finally { setMore(false) }
  }
  const reload = () => run(() => getAdminUsers({ ...qy, q: qy.q || undefined })).then(setData).catch(e => setErr(errorText(e)))

  const features = data?.features || []
  const putFeature = (f: AdminFeature) => setData(d => d && { ...d, features: d.features.map(x => x.key === f.key ? f : x) })
  const putMcp = (key: string, value: boolean | null) => setMcpDefaults(m => m && { ...m, [key]: value })
  const mcp = { defaults: mcpDefaults, onChange: putMcp }

  return (
    <>
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={180} n={2} />}
      {data && (
        <section className="card card-flush" aria-labelledby="users-head">
          <h2 id="users-head" className="adm-cat-head">{t('Personnes de CM')}<span className="adm-count">{data.total}</span></h2>
          <p className="small muted adm-users-intro">
            {t('Un compte Chapote, une adhésion par app : un compte chapote.fr ou music seul n’apparaît pas ici.')}
            {data.counts && <> {t('{n} membres, {w} en liste d’attente.', { n: data.counts.total, w: data.counts.waitlist })}</>}
          </p>
          <div className="adm-users-tools">
            <label className="adm-users-search">
              <Icon name="search" size={16} />
              <input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t('Nom ou e-mail')} aria-label={t('Rechercher une personne')} />
            </label>
            <label className="adm-users-sort small">{t('Tri')}
              <select className="select" value={qy.sort} onChange={e => go({ sort: e.target.value as UsersSort })}>
                {(Object.keys(SORT_LABEL) as UsersSort[]).map(s => <option key={s} value={s}>{t(SORT_LABEL[s])}</option>)}
              </select>
            </label>
            <div className="chips adm-users-chips" role="group" aria-label={t('Filtres')}>
              {STATUS_CHIPS.map(([v, l]) => (
                <button key={v} type="button" className="chip" aria-pressed={qy.filter === v}
                        onClick={() => go({ filter: qy.filter === v ? 'all' : v })}>
                  {v === 'waitlist' && data.counts?.waitlist ? `${t(l)} · ${data.counts.waitlist}` : t(l)}
                </button>
              ))}
              {APPS.map(a => (
                <button key={a} type="button" className="chip" aria-pressed={qy.app === a}
                        onClick={() => go({ app: qy.app === a ? null : a })}>{APP_CHIP[a]}</button>
              ))}
            </div>
          </div>
          {data.items.length === 0 && <p className="muted small adm-users-empty">{t('Personne ne correspond.')}</p>}
          <ul className="adm-users-cards">
            {data.items.map(u => <li key={u.id}><UserCard u={u} features={features} /></li>)}
          </ul>
          {data.items.length > 0 && <UsersTable users={data.items} features={features} />}
          {data.items.length < data.total && (
            <div className="adm-users-more">
              <button type="button" className="btn btn-sm" disabled={more} onClick={loadMore}>
                {more ? t('Chargement…') : t('Afficher plus ({n} restants)', { n: data.total - data.items.length })}
              </button>
            </div>
          )}
        </section>
      )}
      {data && features.some(f => isPlatformFeatureKey(f.key)) && (
        <Features networks features={features.filter(f => isPlatformFeatureKey(f.key))} mcp={mcp} onChange={putFeature} onReload={reload} />
      )}
      {data && features.some(f => !isPlatformFeatureKey(f.key)) && (
        <Features features={features.filter(f => !isPlatformFeatureKey(f.key))} mcp={mcp} onChange={putFeature} onReload={reload} />
      )}
    </>
  )
}

/** « MCP par défaut » de chaque clé (null ou absente : suit l'app) ; `defaults` null : serveur sans canal mcp. */
type McpDefaults = Record<string, boolean | null>
const MCP_DEFAULT_CHOICES: McpDefaultChoice[] = ['app', 'on', 'off']

/** Réglage global de chaque fonctionnalité ; les briques de Chain se règlent dans leur rubrique. `networks` : la carte
 *  des réseaux (un réseau désactivé pour tous n'est plus proposé à la connexion, ses comptes connectés ne publient plus). */
function Features({ features, mcp, onChange, onReload, networks = false }: {
  features: AdminFeature[]; mcp: { defaults: McpDefaults | null; onChange: (key: string, value: boolean | null) => void }
  onChange: (f: AdminFeature) => void; onReload: () => void; networks?: boolean
}) {
  const run = useAdmin()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const head = networks ? 'feat-net-head' : 'feat-head'
  const pick = async (f: AdminFeature, c: GlobalChoice) => {
    if (c === globalChoiceOf(f)) return
    const name = featureLabel(f, getLang())
    if (c !== 'auto' && !await confirmDialog({
      message: c === 'on'
        ? t('Activer « {name} » pour tout le monde ? Les exceptions restent.', { name })
        : t('Désactiver « {name} » pour tout le monde ? Les exceptions restent.', { name }),
      confirmLabel: c === 'on' ? t('Activer pour tous') : t('Désactiver pour tous'), cancelLabel: t('Annuler'), danger: c === 'off',
    })) return
    setBusy(f.key); setErr('')
    try { onChange(await run(() => setFeatureDefault(f.key, enabledOf(c)))); onReload() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const pickMcp = async (f: AdminFeature, c: McpDefaultChoice) => {
    if (!mcp.defaults || c === mcpDefaultChoice(mcp.defaults[f.key])) return
    const ask = mcpDefaultConfirm(c)
    if (ask && !await confirmDialog({
      title: t(ask.title), message: t(ask.message, { name: featureLabel(f, getLang()) }), confirmLabel: t(ask.label),
      cancelLabel: t('Annuler'), danger: ask.danger,
    })) return
    setBusy(f.key); setErr('')
    try { mcp.onChange(f.key, (await run(() => setFeatureMcpDefault(f.key, mcpDefaultValue(c)))).default) }
    catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  return (
    <section className="card card-flush" aria-labelledby={head}>
      <h2 id={head} className="adm-cat-head">{networks ? t('Réseaux') : t('Fonctionnalités')}<span className="adm-count">{features.length}</span></h2>
      {err && <div style={{ padding: '0 16px 8px' }}><Msg kind="err">{err}</Msg></div>}
      {features.map(f => (
        <FeatureRow key={f.key} f={f} mcp={mcp.defaults ? mcp.defaults[f.key] ?? null : undefined}
                    onPick={c => { if (!busy) pick(f, c) }} onMcp={c => { if (!busy) pickMcp(f, c) }} />
      ))}
      {networks ? (
        <p className="adm-notif small muted" style={{ margin: 0 }}>{t('Désactivé pour tous : le réseau n’est plus proposé à la connexion ; ses comptes déjà connectés restent visibles avec leurs statistiques, sans publication. Exception par personne : dans son profil.')}</p>
      ) : <div className="adm-notif">
        <span className="adm-notif-text small">{t('Les briques de Chain Maker (coupure pour tous ou par personne, plans) se règlent dans leur rubrique.')}</span>
        <div className="adm-notif-pick"><Link to="/admin/chain" className="btn btn-sm">{t('Briques et plans')}<Icon name="right" size={16} /></Link></div>
      </div>}
    </section>
  )
}

/** `mcp` : son « MCP par défaut » ; undefined : serveur sans canal mcp, rien à régler. */
function FeatureRow({ f, mcp, onPick, onMcp }: {
  f: AdminFeature; mcp: boolean | null | undefined; onPick: (c: GlobalChoice) => void; onMcp: (c: McpDefaultChoice) => void
}) {
  const name = featureLabel(f, getLang())
  return (
    <div className={`adm-notif${f.default != null ? ' modified' : ''}`}>
      <div className="adm-notif-text">
        <span className="row" style={{ gap: 8 }}>
          <span className="strong">{name}</span>
        </span>
        <details className="adm-feat-info">
          <summary className="tiny muted"><Icon name="info" size={14} />{t('Détails')}</summary>
          <span className="small">{featureDescription(f, getLang())}</span>
          <span className="small muted">{t('Automatique : {rule}', { rule: t(f.auto) })}</span>
        </details>
        {(f.users_on > 0 || f.users_off > 0) && (
          <span className="tiny muted">{t('Exceptions : {on} activées, {off} désactivées', { on: f.users_on, off: f.users_off })}</span>
        )}
      </div>
      <div className="adm-notif-pick">
        <Seg label={t('Réglage de « {name} »', { name })} value={globalChoiceOf(f)} onChange={onPick}
             options={[['auto', t('Auto')], ['on', t('Activé pour tous')], ['off', t('Désactivé pour tous')]]} />
        {mcp !== undefined && (
          <span className="row" style={{ gap: 8 }}>
            <span className="tiny muted">{t('MCP par défaut')}</span>
            <Seg label={t('MCP par défaut de « {name} »', { name })} value={mcpDefaultChoice(mcp)} onChange={onMcp}
                 options={MCP_DEFAULT_CHOICES.map(v => [v, t(MCP_DEFAULT_LABEL[v])])} />
          </span>
        )}
      </div>
    </div>
  )
}

export function Avatar({ u, size = 40 }: { u: Pick<AdminUser, 'avatar_url' | 'name' | 'email'>; size?: number }) {
  if (u.avatar_url) return <img className="adm-avatar" src={u.avatar_url} alt="" width={size} height={size} loading="lazy" style={{ width: size, height: size, objectFit: 'cover' }} />
  return <span className="adm-avatar" aria-hidden="true" style={{ width: size, height: size }}>{(u.name || u.email || '?').trim().charAt(0).toUpperCase()}</span>
}

/** Pastilles des 4 apps : ouvertes ou refusées pour la personne. */
export function AppPills({ apps }: { apps: { app: AppKey; on: boolean }[] }) {
  return (
    <span className="adm-apps">
      {apps.map(a => (
        <span key={a.app} className={`adm-app${a.on ? ' on' : ''}`}
              title={t(a.on ? '{app} : activée' : '{app} : refusée', { app: APP_LABEL[a.app] })}>
          <span aria-hidden="true">{APP_SHORT[a.app]}</span>
          <span className="sr-only">{t(a.on ? '{app} : activée' : '{app} : refusée', { app: APP_LABEL[a.app] })}</span>
        </span>
      ))}
    </span>
  )
}

/** Statut d'adhésion en pastille ; propriétaire et sans adhésion compris, plus « Bêta » pour un accès bêta. */
export function StatusPill({ u }: { u: AdminUser }) {
  const st = statusOf(u)
  return (
    <>
      {st ? <Pill tone={STATUS_TONE[st]} dot>{t(STATUS_LABEL[st])}</Pill> : <Pill dot>{t('Sans adhésion')}</Pill>}
      {st === 'active' && u.cm_access === 'beta' && <Pill tone="ok">{t('Bêta')}</Pill>}
    </>
  )
}

export const roleText = (u: AdminUser) => t(u.owner ? 'Propriétaire' : ROLE_LABEL[roleOf(u)])
const accountsText = (u: AdminUser) => {
  const n = u.accounts?.count ?? 0
  return n === 0 ? t('aucun compte') : n > 1 ? t('{n} comptes', { n }) : t('1 compte')
}
const overridesText = (n: number) => n > 1 ? t('{n} exceptions', { n }) : n === 1 ? t('1 exception') : t('aucune')

/** Une ligne par app et plateforme, la plus récente d'abord ; la dernière connexion (toutes apps) en infobulle. */
function Activity({ u, max }: { u: AdminUser; max?: number }) {
  const [now] = useState(Date.now)
  const list = (u.activity ?? []).slice(0, max)
  const title = `${t('Dernière connexion (toutes les apps)')} : ${u.last_login ? fmtAgo(u.last_login) : t('Jamais')}`
  if (list.length === 0) return <span className="tiny muted" title={title}>{t('Aucune activité depuis 90 jours')}</span>
  return (
    <span className="adm-activity" title={title}>
      {list.map(a => {
        const live = isOnline(a, now)
        return (
          <span key={`${a.app}-${a.platform}`} className={`adm-activity-row${live ? ' live' : ''}`}>
            <i aria-hidden="true" />
            <span>{ACTIVITY_APP[a.app] ?? a.app} · {ACTIVITY_PLATFORM[a.platform] ?? a.platform}</span>
            <b>{live ? t('En ligne') : fmtAgo(a.last_seen_at)}</b>
          </span>
        )
      })}
    </span>
  )
}

/** Lien vers le profil, avec l'adresse de la liste pour le retour. */
function useProfileLink() {
  const { pathname, search } = useLocation()
  return (u: AdminUser) => ({ to: `/admin/utilisateurs/${u.id}`, state: { back: pathname + search } })
}

/** Carte d'une personne (téléphone). */
function UserCard({ u, features }: { u: AdminUser; features: AdminFeature[] }) {
  const link = useProfileLink()(u)
  const n = u.overrides ?? 0
  return (
    <Link className="adm-user-card" to={link.to} state={link.state}>
      <span className="adm-user-top">
        <Avatar u={u} />
        <span className="adm-user-main">
          <span className="strong ellipsis">{u.name || u.email}</span>
          <span className="small muted ellipsis">{u.email}</span>
        </span>
        <StatusPill u={u} />
      </span>
      <span className="adm-user-bottom">
        <AppPills apps={appsOf(u, features)} />
        <span className="tiny muted">{n ? [accountsText(u), overridesText(n)].join(' · ') : accountsText(u)}</span>
        <Activity u={u} max={1} />
      </span>
    </Link>
  )
}

/** Tableau (ordinateur) : une ligne par personne, clic sur la ligne : son profil. */
function UsersTable({ users, features }: { users: AdminUser[]; features: AdminFeature[] }) {
  const nav = useNavigate()
  const linkOf = useProfileLink()
  return (
    <div className="adm-users-table">
      <table>
        <thead>
          <tr>
            <th scope="col">{t('Personne')}</th>
            <th scope="col">{t('Statut · rôle')}</th>
            <th scope="col">{t('Apps')}</th>
            <th scope="col">{t('Comptes')}</th>
            <th scope="col">{t('Exceptions')}</th>
            <th scope="col">{t('Inscription')}</th>
            <th scope="col">{t('Activité')}</th>
          </tr>
        </thead>
        <tbody>
          {users.map(u => {
            const link = linkOf(u)
            const n = u.overrides ?? 0
            return (
              <tr key={u.id} onClick={() => nav(link.to, { state: link.state })}>
                <td>
                  <Link className="adm-user-cell" to={link.to} state={link.state} onClick={e => e.stopPropagation()}>
                    <Avatar u={u} size={32} />
                    <span className="col" style={{ gap: 2, minWidth: 0 }}>
                      <span className="strong ellipsis">{u.name || u.email}</span>
                      <span className="tiny muted ellipsis">{u.email}</span>
                    </span>
                  </Link>
                </td>
                <td><span className="col" style={{ gap: 4, alignItems: 'flex-start' }}><StatusPill u={u} /><span className="tiny muted">{roleText(u)}</span></span></td>
                <td><AppPills apps={appsOf(u, features)} /></td>
                <td className="small">{accountsText(u)}</td>
                <td className={`small${n ? ' adm-warn-text' : ' muted'}`}>{overridesText(n)}</td>
                <td className="small muted">{fmtDateTime(u.created_at)}</td>
                <td><Activity u={u} /></td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
