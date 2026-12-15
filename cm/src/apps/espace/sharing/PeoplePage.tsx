// Partage (/partage) : qui peut voir ou publier sur mes comptes. Action principale : « Donner accès ».
// En haut, seulement s'il y en a : l'invitation reçue par lien (?lien=), les invitations reçues (?invitation= la met en
// avant). Puis trois vues, chacune seulement si elle a du contenu : Personnes (les membres de mes groupes : statut,
// groupes, niveau ; fiche : niveau par groupe, renvoyer, retirer partout), Mes groupes (ceux que j'ai créés ou
// administre, avec leur photo ; fiche : photo, titre, description, comptes, membres, invitations), Partagé avec moi
// (les groupes d'autres personnes dont je suis membre, par propriétaire ; quitter).
// Partager = ajouter quelqu'un à un groupe (fusion du 01/12/2026) : plus d'accès « tous les comptes » ni de compte seul.
// ?groupe=<id> ouvre la fiche du groupe, ?personne=<e-mail> celle de la personne, ?vue= choisit la vue.
// Sans session, /partage?… passe par la connexion ou l'inscription (?suite=) puis revient ici.
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { getInvitations } from '../../../lib/api'
import { removeGroupShare } from './api'
import { Invitations } from './Invitations'
import {
  acceptInviteLink, getDisplayName, getSharedWithMe, getSharingPeople, leaveShare, previewInviteLink, removeEverywhere,
  resendPerson, saveDisplayName, setPersonRole, type ManagedGroup, type SharePerson, type SharedWithMe,
} from './api'
import { GiveAccessSheet, GroupEditor, GroupSheet, KeywordsCheck, RightsNote, RoleSelect, ShareRow } from './groups'
import {
  filterPeople, hasPending, listTools, peopleByGroup, readParams, ROLE_NAME, shareableAccounts, STATUS_NAME, views, type View,
} from './groups-logic'
import { SearchBox } from '../../../ui/list'
import { Avatar, Empty, Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { useLoad, useSession } from '../../../lib/session'
import { useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { GroupAvatar, GroupAvatarOf } from '../../../ui/GroupAvatar'
import { canLeaveAll, sharedGroupDescription } from '../../../core/socle/groups.ts'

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
          <GroupAvatarOf id={d.group_id} name={d.group_name} color={d.group_color} avatar_url={d.group_avatar_url} size={36} known />
          <div className="grow" style={{ minWidth: 0 }}>
            <div className="strong ellipsis">{d.group_name}</div>
            <div className="tiny muted">{[d.owner && t('De {owner}', { owner: d.owner }), n_comptes(d.accounts), t(d.role_label)].filter(Boolean).join(' · ')}</div>
            {d.group_description && <div className="tiny muted" style={{ whiteSpace: 'pre-line' }}>{d.group_description}</div>}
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
              <ShareRow key={g.share_id} lead={<GroupAvatarOf id={g.group_id} name={g.group_name} color={g.group_color} avatar_url={g.group_avatar_url} size={28} />} title={g.group_name} sub={`${n_comptes(g.accounts)} · ${t(STATUS_NAME[g.status])}`}
                        busy={busy === `x${g.share_id}`} removeLabel={t('Retirer de {group}', { group: g.group_name })}
                        onRemove={p.can_manage ? async () => await confirmDialog({ message: t('Retirer l’accès de {email} au groupe « {group} » ?', { email: p.email, group: g.group_name }), confirmLabel: t('Retirer l’accès'), danger: true })
                          && run(`x${g.share_id}`, () => removeGroupShare(g.group_id, g.share_id), t('Accès retiré.'), p.groups.length === 1) : undefined}
                        controls={<>
                          <RoleSelect value={g.role} label={t('Niveau sur {group}', { group: g.group_name })} disabled={!p.can_manage || g.status === 'declined' || busy === `r${g.share_id}`}
                            onChange={r => run(`r${g.share_id}`, () => setPersonRole(p.email, r, [g.group_id]), t('Niveau sur « {group} » : {role}.', { group: g.group_name, role: t(ROLE_NAME[r]) }))} />
                          <KeywordsCheck compact role={g.role} value={!!g.keywords} disabled={!p.can_manage || g.status === 'declined' || busy === `k${g.share_id}`}
                            onChange={v => run(`k${g.share_id}`, () => setPersonRole(p.email, g.role, [g.group_id], v),
                              v ? t('Peut modifier les mots-clés de « {group} ».', { group: g.group_name }) : t('Ne peut plus modifier les mots-clés de « {group} ».', { group: g.group_name }))} />
                        </>} />
            ))}
          </ul>
        </section>
      )}
      <RightsNote />
      {p.can_manage && (
        <div className="row" style={{ gap: 8 }}>
          {hasPending(p) && <button type="button" className="btn btn-sm" disabled={busy === 'resend'} onClick={() => run('resend', () => resendPerson(p.email), t('Invitation renvoyée à {email}.', { email: p.email }))}>{t('Renvoyer l’invitation')}</button>}
          <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy === 'rm'}
                  onClick={async () => await confirmDialog({ message: t('Retirer tous les accès de {email} ? Vos comptes, le planning et la bibliothèque restent.', { email: p.email }), confirmLabel: t('Retirer l’accès partout'), danger: true })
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
                  <GroupAvatar group={g} size={36} />
                  <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
                    <span className="strong ellipsis">{g.name}</span>
                    <span className="tiny muted">{n_comptes(g.accounts.length)} · {n === 0 ? t('pas partagé') : n > 1 ? t('{n} membres', { n }) : t('{n} membre', { n })}</span>
                    {g.description && <span className="tiny muted ellipsis">{g.description}</span>}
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
  const { refresh, reloadGroups, groups } = useSession()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const leave = async (key: string, question: string, org: number, group?: number) => {
    if (!await confirmDialog({ message: question, confirmLabel: group != null ? t('Quitter') : t('Tout quitter'), danger: true })) return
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
                <div className="strong ellipsis">{t('Comptes de {name}', { name: owner })}</div>
                <div className="tiny muted">{n_comptes(s.accounts)} · {t(s.role_label)}</div>
              </div>
            </div>
            <ul className="list">
              {s.groups.map(g => (
                <li key={g.share_id} style={{ flexWrap: 'wrap', padding: '8px 0' }}>
                  <GroupAvatarOf id={g.group_id} name={g.group_name} color={g.group_color} avatar_url={g.group_avatar_url} size={28} />
                  <span className="grow col" style={{ minWidth: 0, gap: 0, flex: '1 1 150px' }}>
                    <span className="small strong ellipsis">{g.group_name}</span>
                    <span className="tiny muted">{n_comptes(g.accounts)} · {t(g.role_label)}</span>
                    {sharedGroupDescription(g, groups) && <span className="tiny muted ellipsis">{sharedGroupDescription(g, groups)}</span>}
                  </span>
                  <button type="button" className="btn btn-sm btn-ghost" disabled={busy === `g${g.group_id}`}
                          onClick={() => leave(`g${g.group_id}`, t('Quitter « {group} » ? Vous n’aurez plus accès à ses comptes.', { group: g.group_name }), s.org_id, g.group_id)}>
                    {t('Quitter')}
                  </button>
                </li>
              ))}
            </ul>
            {canLeaveAll(s) && (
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
  const { groups, accounts, reloadGroups } = useSession()
  const [params, setParams] = useSearchParams()
  const p = readParams(params)
  const people = useLoad(() => getSharingPeople(), [])
  const withMe = useLoad(() => getSharedWithMe(), [])
  const inv = useLoad(() => getInvitations(), [])
  // Retour d'une connexion de compte lancée depuis la fiche d'un groupe (apps/espace/accounts/Callback.tsx) : son message.
  const flash = (useLocation().state as { flash?: string } | null)?.flash
  const [note, setNote] = useState<Note>(flash ? { kind: 'ok', text: flash } : null)
  const [giving, setGiving] = useState<{ group?: number } | null>(null)
  const [creating, setCreating] = useState(false)
  // Groupes relus à l'ouverture ; `groupsRead` : la liste est à jour, même vide (?groupe= d'un groupe disparu
  // chez quelqu'un qui n'a aucun groupe : la note s'affiche au lieu d'attendre).
  const [groupsRead, setGroupsRead] = useState(false)
  useEffect(() => { reloadGroups().catch(() => {}).finally(() => setGroupsRead(true)) }, []) // eslint-disable-line react-hooks/exhaustive-deps -- la session relit déjà les groupes quand reloadGroups change

  const mine = (groups as ManagedGroup[]).filter(g => g.can_share)
  const shareable = shareableAccounts(accounts)
  const peopleList = people.data || []
  const withMeList = withMe.data || []
  const invList = inv.data || []
  const v = views({ people: peopleList.length, groups: mine.length, withMe: withMeList.length, canCreate: shareable.length > 0 }, p.view)
  // Tant qu'une des trois listes n'a pas répondu : squelette (sinon l'état vide clignote chez un invité).
  const loading = [people, withMe, inv].some(x => !x.data && !x.error)
  const canGive = shareable.length > 0 || mine.length > 0

  const patch = (changes: Record<string, string | null>) => setParams(prev => {
    const n = new URLSearchParams(prev)
    for (const [k, val] of Object.entries(changes)) if (val) n.set(k, val); else n.delete(k)
    return n
  }, { replace: true })
  const reloadAll = () => { people.reload(); withMe.reload(); inv.reload() }
  const done = (text?: string) => { reloadAll(); if (text) setNote({ kind: 'ok', text }) }

  // ?groupe= : la fiche d'un de mes groupes, sinon la vue « Partagé avec moi » s'il m'est partagé.
  const openGroup = p.group != null ? mine.find(g => g.id === p.group) || null : null
  const openPerson = p.person ? peopleList.find(x => x.email === p.person) || null : null
  const missingGroup = p.group == null || openGroup || (!groups.length && !groupsRead) || !withMe.data ? null
    : withMe.data.some(s => s.groups.some(g => g.group_id === p.group)) ? 'withMe' : 'gone'
  const groupChanged = useChangedOrMount(p.group, openGroup, groups.length, groupsRead, withMe.data)
  if (groupChanged && missingGroup === 'gone') setNote({ kind: 'info', text: t('Ce groupe n’existe plus, ou vous ne le gérez pas.') })
  useEffect(() => {
    if (missingGroup === 'withMe') patch({ groupe: null, vue: 'avec-moi' })
    else if (missingGroup === 'gone') patch({ groupe: null })
  }, [p.group, openGroup, groups.length, groupsRead, withMe.data, missingGroup]) // eslint-disable-line react-hooks/exhaustive-deps -- patch, recréée à chaque rendu, ne fait qu'écrire l'adresse
  const missingPerson = p.person && !openPerson && people.data ? p.person : null
  const personChanged = useChangedOrMount(p.person, openPerson, people.data)
  if (personChanged && missingPerson) setNote({ kind: 'info', text: t('{email} n’a accès à rien de ce que vous gérez.', { email: missingPerson }) })
  useEffect(() => {
    if (missingPerson) patch({ personne: null })
  }, [p.person, openPerson, people.data, missingPerson]) // eslint-disable-line react-hooks/exhaustive-deps -- patch, recréée à chaque rendu, ne fait qu'écrire l'adresse
  const staleInvitation = p.invitation != null && !!inv.data && !invList.some(i => i.id === p.invitation)

  const nothing = !loading && !people.error && !v.tabs.length && !invList.length && !p.link
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Partage')}</h1>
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
            ? t('Donnez accès à vos comptes à un monteur, un client ou un associé : vous choisissez les comptes et ce qu’il peut faire. Ou rangez vos comptes en groupes (un par client) pour filtrer le planning et les statistiques.')
            : t('Connectez un compte pour pouvoir le partager. Si quelqu’un partage ses comptes avec vous, son invitation apparaîtra ici.')}</p>
          {shareable.length
            ? <div className="row" style={{ gap: 8, justifyContent: 'center' }}>
                <button type="button" className="btn btn-primary" onClick={() => setGiving({})}><Icon name="plus" />{t('Donner accès')}</button>
                <button type="button" className="btn" onClick={() => setCreating(true)}><Icon name="plus" />{t('Nouveau groupe')}</button>
              </div>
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
