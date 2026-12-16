// Utilisateurs (back-office) — un compte Chapote, une adhésion par app (chapote.fr, cm, music, emails).
//  - « Utilisateurs de chapote.fr » : GET /api/admin/users (scope chapote : les membres de chapote.fr, pas les
//    personnes venues seulement de cm ou de music). Un admin de chapote.fr rend admin / retire l'admin
//    (PUT /api/admin/users/{id}/apps/chapote).
//  - « Tous les comptes Chapote » (propriétaire de la plateforme seulement) : scope=all, et pour chaque app le
//    rôle et l'état d'adhésion (PUT /api/admin/users/{id}/apps/{app}).
// Les refus de l'API (409 : propriétaire, son propre rôle d'admin) sont affichés sur la ligne.
import { Fragment, useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, Crown, ShieldCheck } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../AuthContext'
import { useApiResource } from '../hooks/useApiResource'
import { ErrorRetry } from '../components/ErrorRetry'
import SubTabs from '../components/SubTabs'
import { Btn, Card, Chip, SectionTitle } from '../ui'
import { errMsg } from '../utils/errors'
import { formatFr } from '../utils/time'
import type { AppMembership, ChapoteApp, MembershipRole, MembershipStatus } from '../types/auth'

interface AdminUser {
  id: number
  name: string
  email: string
  nickname: string | null
  first_name: string | null
  last_name: string | null
  birth_date: string | null
  auth_source: string
  is_superadmin: boolean // admin de chapote.fr
  is_platform_owner: boolean
  is_active: boolean
  signup_app: string | null
  created_at: string | null
  last_login: string | null
  member: boolean // membre de chapote.fr
  memberships: AppMembership[]
  activity: Activity[]
}

interface Activity { app: string; platform: string; last_seen_at: string }

type Scope = 'chapote' | 'all'

const APPS: ChapoteApp[] = ['chapote', 'cm', 'music', 'emails']
const APP_LABEL: Record<string, string> = { chapote: 'chapote.fr', cm: 'cm', music: 'music', emails: 'emails' }
const STATUS_LABEL: Record<MembershipStatus, string> = {
  active: 'actif', waitlist: 'liste d\'attente', blocked: 'bloqué',
}
const ROLE_LABEL: Record<MembershipRole, string> = { member: 'membre', admin: 'admin', service: 'service' }

const ACTIVITY_APP: Record<string, string> = { chapote: 'chapote.fr', cm: 'cm', music: 'music', ghosthands: 'Ghost Hands' }
const PLATFORM: Record<string, string> = { web: 'web', ios: 'iOS', android: 'Android', mobile: 'app' }
// Les sessions notent leur activité toutes les 10 min, l'app Ghost Hands toutes les 5 min.
const ONLINE_MS = 15 * 60_000

function since(iso: string, now: number): string {
  const min = Math.floor((now - Date.parse(iso)) / 60_000)
  if (min < 1) return 'à l\'instant'
  if (min < 60) return `il y a ${min} min`
  if (min < 1440) return `il y a ${Math.floor(min / 60)} h`
  if (min < 7 * 1440) return `il y a ${Math.floor(min / 1440)} j`
  return formatFr(iso)
}

// Une ligne par app et plateforme, la plus récente d'abord ; la dernière connexion (toutes apps) en infobulle.
function ActivityCell({ u }: { u: AdminUser }) {
  const now = Date.now()
  const title = `Dernière connexion (toutes les apps) : ${u.last_login ? formatFr(u.last_login) : 'jamais'}`
  if (u.activity.length === 0) return <span title={title} style={{ color: 'var(--faint)' }}>aucune depuis 90 j</span>
  return (
    <div title={title} style={{ display: 'flex', flexDirection: 'column', gap: 3, fontSize: 12 }}>
      {u.activity.map(a => {
        const live = now - Date.parse(a.last_seen_at) < ONLINE_MS
        return (
          <span key={`${a.app}-${a.platform}`} style={{ display: 'flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap' }}>
            <span aria-hidden="true" style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none',
              background: live ? 'var(--go)' : 'var(--border)' }} />
            <span style={{ color: 'var(--ink)' }}>{ACTIVITY_APP[a.app] ?? a.app} · {PLATFORM[a.platform] ?? a.platform}</span>
            <span style={{ color: live ? 'var(--go)' : 'var(--mut)', fontWeight: live ? 600 : 400 }}>
              {live ? 'en ligne' : since(a.last_seen_at, now)}
            </span>
          </span>
        )
      })}
    </div>
  )
}

function membershipOf(u: AdminUser, app: ChapoteApp): AppMembership | undefined {
  return u.memberships.find(m => m.app === app)
}

// « cm · liste d'attente », « music · admin », « chapote.fr · membre » : l'état prime quand il n'est pas actif.
function AppChips({ u }: { u: AdminUser }) {
  const list = [...u.memberships].sort((a, b) => APPS.indexOf(a.app) - APPS.indexOf(b.app))
  if (list.length === 0) return <span style={{ color: 'var(--faint)', fontSize: 12 }}>aucune</span>
  return (
    <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
      {list.map(m => {
        const label = APP_LABEL[m.app] ?? m.app
        if (m.status === 'blocked') return <Chip key={m.app} tone="danger">{label} · bloqué</Chip>
        if (m.status === 'waitlist') return <Chip key={m.app} tone="warn">{label} · liste d'attente</Chip>
        if (m.role === 'admin') return <Chip key={m.app} tone="acc">{label} · admin</Chip>
        if (m.role === 'service') return <Chip key={m.app} tone="info">{label} · service</Chip>
        return <Chip key={m.app} tone="mut">{label} · membre</Chip>
      })}
    </div>
  )
}

function UserCell({ u }: { u: AdminUser }) {
  const fullName = [u.first_name, u.last_name].filter(Boolean).join(' ')
  return (
    <>
      <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700 }}>
        {u.name}
        {u.is_platform_owner && <Chip tone="warn"><Crown size={12} /> Propriétaire</Chip>}
      </span>
      <span style={{ display: 'block', fontSize: 11, color: 'var(--faint)' }}>{u.email}</span>
      {(u.nickname || (fullName && fullName !== u.name)) && (
        <span style={{ display: 'block', fontSize: 11, color: 'var(--mut)' }}>
          {u.nickname && <>@{u.nickname}</>}
          {u.nickname && fullName && fullName !== u.name && ' · '}
          {fullName && fullName !== u.name && fullName}
        </span>
      )}
    </>
  )
}

function StatusChip({ u }: { u: AdminUser }) {
  if (!u.is_active) return <Chip tone="danger">Désactivé</Chip>
  if (membershipOf(u, 'chapote')?.status === 'blocked') return <Chip tone="danger">Bloqué</Chip>
  return <Chip tone="go">Actif</Chip>
}

// Ligne dépliée de la console : un rôle et un état par app.
function AppsEditor({ u, busy, onChange }: {
  u: AdminUser
  busy: boolean
  onChange: (app: ChapoteApp, body: { status?: MembershipStatus; role?: MembershipRole }) => void
}) {
  if (u.is_platform_owner) {
    return (
      <div style={{ fontSize: 12.5, color: 'var(--mut)' }}>
        Le propriétaire de la plateforme reste admin de chaque app.
      </div>
    )
  }
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))', gap: 12 }}>
      {APPS.map(app => {
        const m = membershipOf(u, app)
        // waitlist : liste d'attente de la bêta de cm (gardée affichée si une autre app la porte déjà).
        const statuses: MembershipStatus[] = app === 'cm' || m?.status === 'waitlist'
          ? ['active', 'waitlist', 'blocked'] : ['active', 'blocked']
        const roles: MembershipRole[] = m?.role === 'service' ? ['member', 'admin', 'service'] : ['member', 'admin']
        return (
          <div key={app} style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 10, background: 'var(--surface)' }}>
            <div style={{ fontWeight: 700, fontSize: 12.5, marginBottom: 8 }}>
              {APP_LABEL[app]}
              {!m && <span style={{ fontWeight: 400, color: 'var(--faint)' }}> · pas membre</span>}
            </div>
            <label style={{ display: 'block', marginBottom: 6 }}>
              <span className="field-label" style={{ fontSize: 11 }}>État</span>
              <select value={m?.status ?? ''} disabled={busy}
                      onChange={e => onChange(app, { status: e.target.value as MembershipStatus })}>
                {!m && <option value="" disabled>—</option>}
                {statuses.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
              </select>
            </label>
            <label style={{ display: 'block' }}>
              <span className="field-label" style={{ fontSize: 11 }}>Rôle</span>
              <select value={m?.role ?? ''} disabled={busy}
                      onChange={e => onChange(app, { role: e.target.value as MembershipRole })}>
                {!m && <option value="" disabled>—</option>}
                {roles.map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
              </select>
            </label>
          </div>
        )
      })}
    </div>
  )
}

export default function AdminUsers() {
  const { user: me } = useAuth()
  const isOwner = !!me?.is_platform_owner
  const [scope, setScope] = useState<Scope>('chapote')
  const { data, loading, error, reload } = useApiResource<AdminUser[]>(`/api/admin/users?scope=${scope}`)
  // Copie locale : chaque PUT renvoie la ligne à jour, remplacée sans recharger la liste.
  const [rows, setRows] = useState<AdminUser[] | null>(null)
  const [query, setQuery] = useState('')
  const [busyId, setBusyId] = useState<number | null>(null)
  const [rowError, setRowError] = useState<{ id: number; message: string } | null>(null)
  const [openId, setOpenId] = useState<number | null>(null)

  useEffect(() => { setRows(data) }, [data])
  useEffect(() => { setOpenId(null); setRowError(null) }, [scope])

  const filtered = useMemo(() => {
    if (!rows) return []
    const q = query.trim().toLowerCase()
    if (!q) return rows
    return rows.filter(u => [u.name, u.email, u.nickname, u.first_name, u.last_name]
      .some(v => (v || '').toLowerCase().includes(q)))
  }, [rows, query])

  async function update(u: AdminUser, app: ChapoteApp, body: { status?: MembershipStatus; role?: MembershipRole }) {
    setBusyId(u.id)
    setRowError(null)
    try {
      const row = await api<AdminUser>(`/api/admin/users/${u.id}/apps/${app}`, { method: 'PUT', body })
      // En vue chapote.fr, une personne bloquée sur chapote.fr reste listée (l'API la garde aussi).
      setRows(prev => prev ? prev.map(x => (x.id === row.id ? row : x)) : prev)
    } catch (err: unknown) {
      setRowError({ id: u.id, message: errMsg(err, 'La modification a échoué.') })
    } finally {
      setBusyId(null)
    }
  }

  function toggleAdmin(u: AdminUser) {
    if (u.is_superadmin && !window.confirm(`Retirer l'administration de chapote.fr à ${u.name} ?`)) return
    update(u, 'chapote', { role: u.is_superadmin ? 'member' : 'admin' })
  }

  const title = scope === 'all' ? 'Tous les comptes Chapote' : 'Utilisateurs de chapote.fr'
  const tabs = isOwner && (
    <SubTabs<Scope> value={scope} onChange={setScope} maxWidth={420}
                    options={[
                      { value: 'chapote', label: 'Utilisateurs de chapote.fr' },
                      { value: 'all', label: 'Tous les comptes Chapote' },
                    ]} />
  )

  if (error) {
    return (
      <div className="col g18">
        <SectionTitle>{title}</SectionTitle>
        {tabs}
        <ErrorRetry message={error} onRetry={reload} title="Impossible de charger les utilisateurs" />
      </div>
    )
  }
  if (loading || !rows) return <div className="center-page">Chargement…</div>

  const colCount = scope === 'all' ? 6 : 7

  return (
    <div className="col g18">
      <SectionTitle sub={scope === 'all'
                      ? `${rows.length} compte${rows.length > 1 ? 's' : ''} · adhésions à chapote.fr, cm, music et emails`
                      : `${rows.length} membre${rows.length > 1 ? 's' : ''} de chapote.fr`}
                    right={
                      <input type="text" value={query} placeholder="Rechercher par nom, email ou pseudo…"
                             onChange={e => setQuery(e.target.value)} style={{ width: 260 }} />
                    }>
        {title}
      </SectionTitle>
      {tabs}

      <Card nopad>
        <div className="table-scroll">
          <table className="kc">
            <thead>
              {scope === 'all' ? (
                <tr>
                  <th style={{ width: 28 }} /><th>Utilisateur</th><th>Inscrit via</th><th>Statut</th><th>Apps</th>
                  <th>Activité</th>
                </tr>
              ) : (
                <tr>
                  <th>Utilisateur</th><th>Authentification</th><th>Rôle sur chapote.fr</th><th>Statut</th><th>Apps</th>
                  <th>Activité</th><th />
                </tr>
              )}
            </thead>
            <tbody>
              {filtered.map(u => {
                const busy = busyId === u.id
                const err = rowError?.id === u.id && (
                  <tr>
                    <td colSpan={colCount} style={{ paddingTop: 0 }}>
                      <div className="error">{rowError.message}</div>
                    </td>
                  </tr>
                )
                if (scope === 'all') {
                  const open = openId === u.id
                  return (
                    <Fragment key={u.id}>
                      <tr onClick={() => setOpenId(open ? null : u.id)} style={{ cursor: 'pointer' }}>
                        <td>
                          <button type="button" aria-expanded={open}
                                  aria-label={open ? `Replier ${u.name}` : `Gérer les apps de ${u.name}`}
                                  onClick={e => { e.stopPropagation(); setOpenId(open ? null : u.id) }}
                                  style={{ border: 'none', background: 'none', cursor: 'pointer', color: 'var(--mut)', padding: 2 }}>
                            {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                          </button>
                        </td>
                        <td><UserCell u={u} /></td>
                        <td>{u.signup_app ? <Chip tone="mut">{APP_LABEL[u.signup_app] ?? u.signup_app}</Chip>
                                          : <span style={{ color: 'var(--faint)' }}>—</span>}</td>
                        <td>{u.is_active ? <Chip tone="go">Actif</Chip> : <Chip tone="danger">Désactivé</Chip>}</td>
                        <td><AppChips u={u} /></td>
                        <td><ActivityCell u={u} /></td>
                      </tr>
                      {open && (
                        <tr>
                          <td colSpan={colCount} style={{ background: 'var(--surface2)' }}>
                            <AppsEditor u={u} busy={busy} onChange={(app, body) => update(u, app, body)} />
                          </td>
                        </tr>
                      )}
                      {err}
                    </Fragment>
                  )
                }
                return (
                  <Fragment key={u.id}>
                    <tr>
                      <td><UserCell u={u} /></td>
                      <td>{u.auth_source === 'google' ? <Chip tone="acc">Google</Chip> : <Chip tone="mut">Local</Chip>}</td>
                      <td>
                        {u.is_superadmin
                          ? <Chip tone="acc"><ShieldCheck size={13} /> Admin</Chip>
                          : <Chip tone="mut">Membre</Chip>}
                      </td>
                      <td><StatusChip u={u} /></td>
                      <td><AppChips u={u} /></td>
                      <td><ActivityCell u={u} /></td>
                      <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                        {!u.is_platform_owner && (
                          <Btn small kind={u.is_superadmin ? 'ghost' : 'soft'} disabled={busy}
                               onClick={() => toggleAdmin(u)}>
                            {busy ? '…' : u.is_superadmin ? 'Retirer admin' : 'Rendre admin'}
                          </Btn>
                        )}
                      </td>
                    </tr>
                    {err}
                  </Fragment>
                )
              })}
              {filtered.length === 0 && (
                <tr><td colSpan={colCount} style={{ color: 'var(--faint)', padding: 18, textAlign: 'center' }}>
                  {query ? <>Aucun compte ne correspond à « {query} ».</> : 'Aucun compte.'}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
