// Partage (/partage) : qui peut voir ou publier sur mes comptes. Action principale : « Donner accès ».
// En haut, seulement s'il y en a : l'invitation reçue par lien (?lien=), les invitations reçues (?invitation= la met en
// avant). Puis trois vues, chacune seulement si elle a du contenu : Personnes (tous ceux qui ont accès à ce que je
// gère : statut, groupes, niveau ; fiche : niveau par groupe, renvoyer, retirer partout), Mes groupes (ceux que j'ai
// créés ou administre ; fiche : comptes, personnes, invitations), Partagé avec moi (propriétaire, niveau, quitter).
// ?groupe=<id> ouvre la fiche du groupe, ?personne=<e-mail> celle de la personne, ?vue= choisit la vue.
// Sans session, /partage?… passe par la connexion ou l'inscription (?suite=) puis revient ici.
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { acceptInvitation, declineInvitation, getInvitations, removeGroupShare, type CmRole, type Invitation } from '../api'
import {
  acceptInviteLink, getDisplayName, getSharedWithMe, getSharingPeople, leaveShare, previewInviteLink, removeEverywhere,
  resendPerson, saveDisplayName, setPersonRole, type ManagedGroup, type SharePerson, type SharedWithMe,
} from '../api/partage'
import { GiveAccessSheet, GroupEditor, GroupSheet, RightsNote, RoleSelect, ShareRow } from '../components/groups'
import {
  filterPeople, hasPending, listTools, peopleByGroup, readParams, ROLE_NAME, shareableAccounts, STATUS_NAME, views, type View,
} from '../components/groups-logic'
import { SearchBox } from '../components/list'
import { Avatar, Empty, GroupDot, Icon, Msg, Sheet, Skeleton } from '../components/ui'
import { useLoad, useSession } from '../session'
import { t } from '../i18n'

const n_comptes = (n: number) => (n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n }))
type Note = { kind: 'ok' | 'err' | 'info'; text: string } | null
const VIEW_LABEL: Record<View, string> = { personnes: 'Personnes', groupes: 'Mes groupes', 'avec-moi': 'Partagé avec moi' }

// ---------------------------------------------------------------------------
// Invitation reçue par lien (?lien=)
// ---------------------------------------------------------------------------

function LinkInvite({ token, onDone, onClose }: { token: string; onDone: (text: string) => void; onClose: () => void }) {
  const { refresh, reloadGroups } = useSession()
  const info = useLoad(() => previewInviteLink(token), [token])
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const join = async () => {
    setErr(''); setBusy(true)
    try { const r = await acceptInviteLink(token); await refresh(); await reloadGroups(); onDone(t('Vous avez maintenant accès à « {group} ».', { group: r.group_name })) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const d = info.data
  return (
    <section className="card col" aria-labelledby="t-link" style={{ gap: 10, borderColor: 'var(--primary)' }}>
      <h2 id="t-link">{t('Invitation par lien')}</h2>
      {info.error && <Msg kind="err">{info.error}</Msg>}
      {!d && !info.error && <Skeleton h={48} />}
      {d && (
        <div className="row-nw" style={{ gap: 10 }}>
          <GroupDot color={d.group_color} />
          <div className="grow" style={{ minWidth: 0 }}>
            <div className="strong ellipsis">{d.group_name}</div>
            <div className="tiny muted">{[d.owner && t('De {owner}', { owner: d.owner }), n_comptes(d.accounts), t(d.role_label)].filter(Boolean).join(' · ')}</div>
          </div>
        </div>
      )}
      {d?.already_member && <p className="small muted" style={{ margin: 0 }}>{t('Vous avez déjà accès à ce groupe.')}</p>}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw">
        <button type="button" className="btn grow" onClick={onClose}>{d?.already_member || info.error ? t('Fermer') : t('Plus tard')}</button>
        {d && !d.already_member && <button type="button" className="btn btn-primary grow" disabled={busy} onClick={join}>{t('Rejoindre')}</button>}
      </div>
    </section>
  )
}

// ---------------------------------------------------------------------------
// Invitations reçues
// ---------------------------------------------------------------------------

function Invitations({ list, highlight, onAnswered }: { list: Invitation[]; highlight: number | null; onAnswered: (text: string) => void }) {
  const { refresh, reloadGroups } = useSession()
  const [busy, setBusy] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const ref = useRef<HTMLLIElement>(null)
  useEffect(() => { ref.current?.scrollIntoView({ block: 'center' }) }, [highlight])
  const answer = async (i: Invitation, yes: boolean) => {
    setBusy(i.id); setErr('')
    try {
      if (yes) await acceptInvitation(i.id); else await declineInvitation(i.id)
      await refresh(); await reloadGroups()
      onAnswered(yes ? t('Vous avez maintenant accès à « {group} ».', { group: i.group_name }) : t('Invitation refusée.'))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  return (
    <section className="card col" aria-labelledby="t-inv" style={{ gap: 6, borderColor: 'var(--primary)' }}>
      <h2 id="t-inv">{t('Invitations reçues')}</h2>
      {err && <Msg kind="err">{err}</Msg>}
      <ul className="list">
        {list.map(i => (
          <li key={i.id} ref={i.id === highlight ? ref : undefined} style={{ flexWrap: 'wrap', ...(i.id === highlight ? { background: 'var(--surface-2)', margin: '0 -12px', padding: '12px' } : {}) }}>
            <GroupDot color={i.group_color} />
            <div className="grow" style={{ flex: '1 1 200px', minWidth: 0 }}>
              <div className="strong ellipsis">{i.group_name}</div>
              <div className="tiny muted">
                {[(i.invited_by || i.owner) && t('De {owner}', { owner: i.invited_by || i.owner }), n_comptes(i.accounts), t(i.role_label)].filter(Boolean).join(' · ')}
              </div>
            </div>
            <div className="row-nw" style={{ gap: 8, marginLeft: 'auto' }}>
              <button type="button" className="btn btn-sm" disabled={busy === i.id} onClick={() => answer(i, false)}>{t('Refuser')}</button>
              <button type="button" className="btn btn-sm btn-primary" disabled={busy === i.id} onClick={() => answer(i, true)}>{t('Accepter')}</button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

// ---------------------------------------------------------------------------
// Personnes
// ---------------------------------------------------------------------------

function personLine(p: SharePerson) {
  return [t(STATUS_NAME[p.status]), n_comptes(p.accounts), t(ROLE_NAME[p.role])].join(' · ')
}

function PeopleView({ people, onOpen }: { people: SharePerson[]; onOpen: (p: SharePerson) => void }) {
  const tools = listTools(people.length)
  const [pending, setPending] = useState(false)
  const [q, setQ] = useState('')
  const shown = filterPeople(people, { pending, q })
  const waiting = people.filter(hasPending).length
  return (
    <section className="col" style={{ gap: 10 }} aria-label={t('Personnes')}>
      {tools.search && <SearchBox value={q} onChange={setQ} label={t('Rechercher une personne (nom, e-mail)')} />}
      {tools.chips && waiting > 0 && (
        <div className="chips" role="group" aria-label={t('Filtre')}>
          <button type="button" className="chip" aria-pressed={!pending} onClick={() => setPending(false)}>{t('Toutes')} · {people.length}</button>
          <button type="button" className="chip" aria-pressed={pending} onClick={() => setPending(true)}>{t('En attente')} · {waiting}</button>
        </div>
      )}
      {!shown.length && <p className="small muted" style={{ margin: 0 }}>{t('Personne ne correspond.')}</p>}
      {shown.length > 0 && (
        <ul className="list card">
          {shown.map(p => (
            <li key={p.email}>
              <button type="button" className="row-nw grow" onClick={() => onOpen(p)}
                      style={{ border: 0, background: 'transparent', color: 'inherit', font: 'inherit', textAlign: 'left', cursor: 'pointer', padding: 0, gap: 12, minWidth: 0, minHeight: 44 }}>
                <Avatar src={null} name={p.name || p.email} />
                <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
                  <span className="strong ellipsis">{p.name || p.email}</span>
                  <span className="tiny muted ellipsis">{personLine(p)}</span>
                </span>
                {p.status === 'pending' && <span className="dot" aria-hidden="true" style={{ background: 'var(--primary)' }} />}
                <Icon name="right" size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function PersonSheet({ p, onClose, onChanged }: { p: SharePerson; onClose: () => void; onChanged: (text?: string) => void }) {
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const run = async (key: string, fn: () => Promise<unknown>, done?: string, close = false) => {
    setErr(''); setOk(''); setBusy(key)
    try { await fn(); if (close) { onChanged(done); onClose() } else { onChanged(); if (done) setOk(done) } }
    catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  const who = p.name || p.email
  const legacyEditable = p.can_manage && p.groups.length === 0 && p.other_access.some(o => !o.owner && !o.team_admin)
  return (
    <Sheet title={who} onClose={onClose} labelledBy="ps-title">
      <p className="small muted" style={{ margin: '-8px 0 0' }}>{p.name ? `${p.email} · ` : ''}{t(STATUS_NAME[p.status])}{!p.has_account ? ` · ${t('pas encore de compte Chapote')}` : ''}</p>
      {err && <Msg kind="err">{err}</Msg>}
      {ok && <Msg kind="ok">{ok}</Msg>}
      {p.groups.length > 0 && (
        <section className="col" style={{ gap: 4 }} aria-labelledby="ps-groups">
          <h3 id="ps-groups" className="small strong" style={{ margin: 0 }}>{t('Groupes')}</h3>
          <ul className="list">
            {p.groups.map(g => (
              <ShareRow key={g.share_id} lead={<GroupDot color={g.group_color} />} title={g.group_name} sub={`${n_comptes(g.accounts)} · ${t(STATUS_NAME[g.status])}`}
                        busy={busy === `x${g.share_id}`} removeLabel={t('Retirer de {group}', { group: g.group_name })}
                        onRemove={p.can_manage ? () => window.confirm(t('Retirer l’accès de {email} au groupe « {group} » ?', { email: p.email, group: g.group_name }))
                          && run(`x${g.share_id}`, () => removeGroupShare(g.group_id, g.share_id), t('Accès retiré.'), p.groups.length === 1 && !p.other_access.length) : undefined}
                        controls={<RoleSelect value={g.role} label={t('Niveau sur {group}', { group: g.group_name })} disabled={!p.can_manage || g.status === 'declined' || busy === `r${g.share_id}`}
                          onChange={r => run(`r${g.share_id}`, () => setPersonRole(p.email, r, [g.group_id]), t('Niveau sur « {group} » : {role}.', { group: g.group_name, role: t(ROLE_NAME[r]) }))} />} />
            ))}
          </ul>
        </section>
      )}
      {p.other_access.length > 0 && (
        <section className="col" style={{ gap: 4 }} aria-labelledby="ps-other">
          <h3 id="ps-other" className="small strong" style={{ margin: 0 }}>{t('Autres accès')}</h3>
          <ul className="list">
            {p.other_access.map(o => (
              <li key={o.org_id} style={{ flexWrap: 'wrap', padding: '8px 0' }}>
                <span className="grow col" style={{ minWidth: 0, gap: 0, flex: '1 1 150px' }}>
                  <span className="small strong">{o.owner ? t('Propriétaire des comptes') : o.all ? t('Tous les comptes') : n_comptes(o.accounts)}</span>
                  <span className="tiny muted">{o.pending ? t('En attente') : t('A accepté')}{!o.all && !o.owner ? ` · ${t('partage d’avant les groupes')}` : ''}</span>
                </span>
                {legacyEditable && !o.owner && !o.team_admin
                  ? <RoleSelect value={o.role} label={t('Niveau')} noAdmin={o.all} disabled={busy === `o${o.org_id}`}
                                onChange={r => run(`o${o.org_id}`, () => setPersonRole(p.email, r as CmRole), t('Niveau mis à jour.'))} />
                  : <span className="tiny muted">{t(o.role_label)}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      <RightsNote />
      {p.can_manage && (
        <div className="row" style={{ gap: 8 }}>
          {hasPending(p) && <button type="button" className="btn btn-sm" disabled={busy === 'resend'} onClick={() => run('resend', () => resendPerson(p.email), t('Invitation renvoyée à {email}.', { email: p.email }))}>{t('Renvoyer l’invitation')}</button>}
          <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy === 'rm'}
                  onClick={() => window.confirm(t('Retirer tous les accès de {email} ? Vos comptes, le planning et la bibliothèque restent.', { email: p.email }))
                    && run('rm', () => removeEverywhere(p.email), t('Accès de {email} retirés.', { email: p.email }), true)}>
            {t('Retirer l’accès partout')}
          </button>
        </div>
      )}
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Mes groupes
// ---------------------------------------------------------------------------

function GroupsView({ groups, people, canCreate, onOpen, onCreate }: { groups: ManagedGroup[]; people: SharePerson[]; canCreate: boolean; onOpen: (g: ManagedGroup) => void; onCreate: () => void }) {
  const [q, setQ] = useState('')
  const count = useMemo(() => peopleByGroup(people), [people])
  const shown = groups.filter(g => !q.trim() || g.name.toLowerCase().includes(q.trim().toLowerCase()))
  return (
    <section className="col" style={{ gap: 10 }} aria-label={t('Mes groupes')}>
      <div className="row" style={{ gap: 8, justifyContent: 'space-between' }}>
        <p className="small muted" style={{ margin: 0, flex: '1 1 240px' }}>{t('Un groupe réunit les comptes d’un client ou d’un projet, pour les partager d’un coup.')}</p>
        {canCreate && <button type="button" className="btn btn-sm" onClick={onCreate}><Icon name="plus" size={16} />{t('Nouveau groupe')}</button>}
      </div>
      {listTools(groups.length).search && <SearchBox value={q} onChange={setQ} label={t('Rechercher un groupe')} />}
      {groups.length === 0 && <p className="small muted" style={{ margin: 0 }}>{t('Aucun groupe pour l’instant.')}</p>}
      {groups.length > 0 && !shown.length && <p className="small muted" style={{ margin: 0 }}>{t('Aucun groupe ne correspond.')}</p>}
      {shown.length > 0 && (
        <ul className="list card">
          {shown.map(g => {
            const n = count.get(g.id) || 0
            return (
              <li key={g.id}>
                <button type="button" className="row-nw grow" onClick={() => onOpen(g)}
                        style={{ border: 0, background: 'transparent', color: 'inherit', font: 'inherit', textAlign: 'left', cursor: 'pointer', padding: 0, gap: 12, minWidth: 0, minHeight: 44 }}>
                  <GroupDot color={g.color} />
                  <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
                    <span className="strong ellipsis">{g.name}</span>
                    <span className="tiny muted">{n_comptes(g.accounts.length)} · {n === 0 ? t('pas partagé') : n > 1 ? t('{n} personnes', { n }) : t('{n} personne', { n })}</span>
                  </span>
                  <Icon name="right" size={16} />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

// ---------------------------------------------------------------------------
// Partagé avec moi
// ---------------------------------------------------------------------------

function WithMeView({ list, onChanged }: { list: SharedWithMe[]; onChanged: (text: string) => void }) {
  const { refresh, reloadGroups } = useSession()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const leave = async (key: string, question: string, org: number, group?: number) => {
    if (!window.confirm(question)) return
    setBusy(key); setErr('')
    try { await leaveShare(org, group); await refresh(); await reloadGroups(); onChanged(t('C’est fait : vous n’y avez plus accès.')) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  return (
    <section className="col" style={{ gap: 10 }} aria-label={t('Partagé avec moi')}>
      {err && <Msg kind="err">{err}</Msg>}
      {list.map(s => {
        const owner = s.owner || t('Quelqu’un')
        return (
          <div key={s.org_id} className="card col" style={{ gap: 4 }}>
            <div className="row-nw" style={{ gap: 10 }}>
              <Avatar src={null} name={owner} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div className="strong ellipsis">{t('De {owner}', { owner })}</div>
                <div className="tiny muted">{n_comptes(s.accounts)} · {t(s.role_label)}</div>
              </div>
            </div>
            <ul className="list">
              {s.full_access && (
                <li style={{ padding: '8px 0' }}>
                  <Icon name="users" size={16} />
                  <span className="grow small">{t('Tous ses comptes')}</span>
                  <span className="tiny muted">{t(s.full_access.role_label)}</span>
                </li>
              )}
              {s.groups.map(g => (
                <li key={g.share_id} style={{ flexWrap: 'wrap', padding: '8px 0' }}>
                  <GroupDot color={g.group_color} />
                  <span className="grow col" style={{ minWidth: 0, gap: 0, flex: '1 1 150px' }}>
                    <span className="small strong ellipsis">{g.group_name}</span>
                    <span className="tiny muted">{n_comptes(g.accounts)} · {t(g.role_label)}</span>
                  </span>
                  <button type="button" className="btn btn-sm btn-ghost" disabled={busy === `g${g.group_id}`}
                          onClick={() => leave(`g${g.group_id}`, t('Quitter « {group} » ? Vous n’aurez plus accès à ses comptes.', { group: g.group_name }), s.org_id, g.group_id)}>
                    {t('Quitter')}
                  </button>
                </li>
              ))}
            </ul>
            {(s.full_access || s.groups.length > 1) && (
              <button type="button" className="btn btn-sm btn-ghost btn-danger" style={{ alignSelf: 'flex-start' }} disabled={busy === `o${s.org_id}`}
                      onClick={() => leave(`o${s.org_id}`, t('Ne plus avoir accès à rien de ce que {owner} partage avec vous ?', { owner }), s.org_id)}>
                {t('Tout quitter')}
              </button>
            )}
          </div>
        )
      })}
    </section>
  )
}

// ---------------------------------------------------------------------------
// Votre nom affiché
// ---------------------------------------------------------------------------

function DisplayName() {
  const { refresh } = useSession()
  const [name, setName] = useState<string | null>(null)
  const [saved, setSaved] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { getDisplayName().then(n => { setName(n); setSaved(n) }).catch(() => setName(null)) }, [])
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { const r = await saveDisplayName((name || '').trim()); setName(r.display_name); setSaved(r.display_name); await refresh() }
    catch (ex) { setErr((ex as Error).message) } finally { setBusy(false) }
  }
  if (name === null) return null
  return (
    <form className="card col set-card" onSubmit={save} aria-labelledby="t-name">
      <h2 id="t-name">{t('Votre nom affiché')}</h2>
      <div className="row" style={{ alignItems: 'flex-end', gap: 8 }}>
        <label className="field grow" style={{ flex: '1 1 220px' }}>
          <span className="sr-only">{t('Votre nom affiché')}</span>
          <input className="input" value={name} maxLength={120} onChange={e => setName(e.target.value)} placeholder={t('Ex. Studio Nathan')} autoComplete="name" />
        </label>
        <button className="btn" disabled={busy || !name.trim() || name.trim() === saved}>{t('Enregistrer')}</button>
      </div>
      <p className="field-hint" style={{ margin: 0 }}>{t('Ce que voient les personnes avec qui vous partagez, dans leurs invitations et leur page Partage. C’est aussi le nom de votre compte.')}</p>
      {err && <Msg kind="err">{err}</Msg>}
    </form>
  )
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function People() {
  const { groups, accounts, spaces, reloadGroups } = useSession()
  const [params, setParams] = useSearchParams()
  const p = readParams(params)
  const people = useLoad(() => getSharingPeople(), [])
  const withMe = useLoad(() => getSharedWithMe(), [])
  const inv = useLoad(() => getInvitations(), [])
  // Retour d'une connexion de compte lancée depuis la fiche d'un groupe (pages/Callback.tsx) : son message.
  const flash = (useLocation().state as { flash?: string } | null)?.flash
  const [note, setNote] = useState<Note>(flash ? { kind: 'ok', text: flash } : null)
  const [giving, setGiving] = useState<{ group?: number } | null>(null)
  const [creating, setCreating] = useState(false)
  // Groupes relus à l'ouverture ; `groupsRead` : la liste est à jour, même vide (?groupe= d'un groupe disparu
  // chez quelqu'un qui n'a aucun groupe : la note s'affiche au lieu d'attendre).
  const [groupsRead, setGroupsRead] = useState(false)
  useEffect(() => { reloadGroups().catch(() => {}).finally(() => setGroupsRead(true)) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const mine = (groups as ManagedGroup[]).filter(g => g.can_share)
  const shareable = shareableAccounts(accounts, spaces)
  const peopleList = people.data || []
  const withMeList = withMe.data || []
  const invList = inv.data || []
  const v = views({ people: peopleList.length, groups: mine.length, withMe: withMeList.length, canCreate: shareable.length > 0 }, p.view)
  // Tant qu'une des trois listes n'a pas répondu : squelette (sinon l'état vide clignote chez un invité).
  const loading = [people, withMe, inv].some(x => !x.data && !x.error)
  const canGive = shareable.length > 0 || mine.length > 0

  const patch = (changes: Record<string, string | null>) => setParams(prev => {
    const n = new URLSearchParams(prev)
    for (const [k, val] of Object.entries(changes)) (val ? n.set(k, val) : n.delete(k))
    return n
  }, { replace: true })
  const reloadAll = () => { people.reload(); withMe.reload(); inv.reload() }
  const done = (text?: string) => { reloadAll(); if (text) setNote({ kind: 'ok', text }) }

  // ?groupe= : la fiche d'un de mes groupes, sinon la vue « Partagé avec moi » s'il m'est partagé.
  const openGroup = p.group != null ? mine.find(g => g.id === p.group) || null : null
  const openPerson = p.person ? peopleList.find(x => x.email === p.person) || null : null
  useEffect(() => {
    if (p.group == null || openGroup || (!groups.length && !groupsRead) || !withMe.data) return
    if (withMe.data.some(s => s.groups.some(g => g.group_id === p.group))) patch({ groupe: null, vue: 'avec-moi' })
    else { setNote({ kind: 'info', text: t('Ce groupe n’existe plus, ou vous ne le gérez pas.') }); patch({ groupe: null }) }
  }, [p.group, openGroup, groups.length, groupsRead, withMe.data]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!p.person || openPerson || !people.data) return
    setNote({ kind: 'info', text: t('{email} n’a accès à rien de ce que vous gérez.', { email: p.person }) }); patch({ personne: null })
  }, [p.person, openPerson, people.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const staleInvitation = p.invitation != null && !!inv.data && !invList.some(i => i.id === p.invitation)

  const nothing = !loading && !people.error && !v.tabs.length && !invList.length && !p.link
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Partage')}</h1>
          <p>{t('Choisissez qui peut voir ou publier sur vos comptes.')}</p>
        </div>
        {canGive && !nothing && <button type="button" className="btn btn-primary" onClick={() => setGiving({})}><Icon name="plus" />{t('Donner accès')}</button>}
      </div>
      {note && <Msg kind={note.kind}>{note.text}</Msg>}
      {people.error && <Msg kind="err">{people.error}</Msg>}
      {p.link && <LinkInvite token={p.link} onClose={() => patch({ lien: null })} onDone={text => { patch({ lien: null, vue: 'avec-moi' }); done(text) }} />}
      {staleInvitation && <Msg kind="info">{t('Cette invitation n’attend plus de réponse, ou elle a été envoyée à une autre adresse que la vôtre.')}</Msg>}
      {invList.length > 0 && <Invitations list={invList} highlight={p.invitation} onAnswered={text => { patch({ invitation: null }); done(text) }} />}

      {loading && <Skeleton h={64} n={3} />}
      {nothing && (
        <Empty title={shareable.length ? t('Travaillez à plusieurs') : t('Rien de partagé pour l’instant')} icon="users">
          <p style={{ margin: '0 0 14px' }}>{shareable.length
            ? t('Donnez accès à vos comptes à un monteur, un client ou un associé : vous choisissez les comptes et ce qu’il peut faire.')
            : t('Connectez un compte pour pouvoir le partager. Si quelqu’un partage ses comptes avec vous, son invitation apparaîtra ici.')}</p>
          {shareable.length
            ? <button type="button" className="btn btn-primary" onClick={() => setGiving({})}><Icon name="plus" />{t('Donner accès')}</button>
            : <Link to="/comptes" className="btn btn-primary"><Icon name="plus" />{t('Connecter un compte')}</Link>}
        </Empty>
      )}

      {v.tabs.length > 1 && (
        <div className="picker-tabs" role="tablist" aria-label={t('Vues du partage')} style={{ maxWidth: 560 }}>
          {v.tabs.map(tab => (
            <button key={tab} type="button" role="tab" aria-selected={v.open === tab} onClick={() => patch({ vue: tab })} style={{ whiteSpace: 'nowrap', fontSize: 13.5, padding: '0 8px' }}>
              {t(VIEW_LABEL[tab])}
            </button>
          ))}
        </div>
      )}
      {v.tabs.length === 1 && v.open && <h2 style={{ margin: 0 }}>{t(VIEW_LABEL[v.open])}</h2>}
      {v.open === 'personnes' && <PeopleView people={peopleList} onOpen={x => patch({ personne: x.email })} />}
      {v.open === 'groupes' && <GroupsView groups={mine} people={peopleList} canCreate={shareable.length > 0} onOpen={g => patch({ groupe: String(g.id) })} onCreate={() => setCreating(true)} />}
      {v.open === 'avec-moi' && <WithMeView list={withMeList} onChanged={text => done(text)} />}

      {!nothing && !loading && <DisplayName />}
      {!nothing && !loading && <p className="tiny muted" style={{ margin: 0 }}>{t('Un compte reste à la personne qui l’a connecté : retirer un accès ne le déconnecte pas, et vos publications restent.')}</p>}

      {giving && <GiveAccessSheet groupId={giving.group} onClose={() => setGiving(null)} onDone={text => { setGiving(null); done(text) }} />}
      {creating && <GroupEditor group={null} onClose={() => setCreating(false)}
                                onSaved={async g => { setCreating(false); await reloadGroups(); setNote({ kind: 'ok', text: t('Groupe « {group} » créé.', { group: g.name }) }); patch({ vue: 'groupes', groupe: String(g.id) }) }} />}
      {openGroup && <GroupSheet key={openGroup.id} g={openGroup} onClose={() => patch({ groupe: null })} onChanged={done} />}
      {openPerson && <PersonSheet key={openPerson.email} p={openPerson} onClose={() => patch({ personne: null })} onChanged={done} />}
    </>
  )
}
