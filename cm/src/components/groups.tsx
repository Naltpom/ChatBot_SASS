// Groupes et accès, pour la page Partage (seul endroit où l'on crée, modifie et partage un groupe) :
// - « Donner accès » (action principale) : comptes cochés ou groupe existant, e-mail, niveau expliqué ;
// - fiche d'un groupe : ses comptes (ajouter les miens, en retirer), ses personnes (niveau, renvoyer, retirer),
//   inviter par e-mail ou par lien ; renommer / supprimer pour son créateur seulement ;
// - créer un groupe (pour ranger des comptes, sans forcément le partager).
// Règles (nombre d'éléments → outils de liste, comptes d'un même propriétaire…) : ./groups-logic.ts.
import { useMemo, useState, type FormEvent, type ReactNode } from 'react'
import {
  addGroupShare, createGroup, deleteGroup, getGroupShares, GROUP_COLORS, PLATFORM_LABEL, removeGroupShare, updateGroup,
  type Account, type CmRole, type GroupColor, type GroupShare, type Platform,
} from '../api'
import {
  createInviteLink, giveAccess, resendGroupShare, revokeInviteLinks, startOAuthInGroup, type InviteLink, type ManagedGroup,
} from '../api/partage'
import { useLoad, useSession } from '../session'
import { t } from '../i18n'
import {
  accKey, addableToGroup, filterAccounts, fromKey, listTools, markGroupConnect, lockedSpace, platformsOf, RESERVED, ROLE_NAME, ROLES,
  sectionsByGroup, shareableAccounts, STATUS_NAME, toggleAll,
} from './groups-logic'
import { SearchBox } from './list'
import { PlatformLogo } from './PlatformLogo'
import { Avatar, GroupDot, Icon, Msg, Seg, Sheet } from './ui'
import { confirmDialog } from './confirm'
import { connectChoices } from '../pages/accounts-logic'

export const COLOR_LABEL: Record<GroupColor, string> = { blue: 'Bleu', orange: 'Orange', green: 'Vert', purple: 'Violet', pink: 'Rose', teal: 'Turquoise', amber: 'Ambre', slate: 'Gris',
  red: 'Rouge', indigo: 'Indigo', cyan: 'Cyan', lime: 'Citron vert', rose: 'Framboise', sky: 'Ciel', emerald: 'Émeraude', brown: 'Marron' }

const n_comptes = (n: number) => (n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n }))
const isEmail = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim())

// ---------------------------------------------------------------------------
// Niveau d'accès, expliqué
// ---------------------------------------------------------------------------

export function RoleChoice({ value, onChange, name, legend }: { value: CmRole; onChange: (r: CmRole) => void; name: string; legend: string }) {
  return (
    <fieldset className="col" style={{ gap: 2 }}>
      <legend>{legend}</legend>
      {ROLES.map(([v, l, d]) => (
        <label key={v} className="check">
          <input type="radio" name={name} checked={value === v} onChange={() => onChange(v)} />
          <span><b>{t(l)}</b><br /><span className="field-hint">{t(d)}</span></span>
        </label>
      ))}
      <RightsNote />
    </fieldset>
  )
}

/** Ce qu'aucun niveau ne permet (réservé au créateur du groupe ou au propriétaire du compte). */
export function RightsNote() {
  return (
    <details className="tiny muted" style={{ marginTop: 6 }}>
      <summary style={{ cursor: 'pointer' }}>{t('Ce qui reste à vous')}</summary>
      <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
        <li>{t('Le niveau ne vaut que pour les comptes partagés : vos autres comptes restent invisibles.')}</li>
        {RESERVED.map(r => <li key={r}>{t(r)}</li>)}
      </ul>
    </details>
  )
}

export function RoleSelect({ value, onChange, disabled, label, noAdmin }: { value: CmRole; onChange: (r: CmRole) => void; disabled?: boolean; label: string; noAdmin?: boolean }) {
  return (
    <select className="select select-sm" aria-label={label} value={value} disabled={disabled} onChange={e => onChange(e.target.value as CmRole)}>
      {ROLES.filter(([v]) => !noAdmin || v !== 'admin' || value === 'admin').map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
    </select>
  )
}

/** « Peut modifier les mots-clés » (réponses automatiques) : en plus de « Peut publier » ; inclus en Admin, jamais
 * en Lecture seule. */
export function KeywordsCheck({ role, value, onChange, disabled, compact }: { role: CmRole; value: boolean; onChange: (v: boolean) => void; disabled?: boolean; compact?: boolean }) {
  if (role === 'viewer') return null
  const admin = role === 'admin'
  return (
    <label className={`check small${disabled || admin ? ' disabled' : ''}`} style={compact ? { paddingTop: 0, minHeight: 0, alignItems: 'center' } : undefined}>
      <input type="checkbox" checked={admin || value} disabled={disabled || admin} onChange={e => onChange(e.target.checked)} />
      <span>{t('Peut modifier les mots-clés')}{admin && <span className="muted tiny"> · {t('inclus en Admin')}</span>}
        {!compact && <><br /><span className="muted tiny">{t('Réponses automatiques de l’onglet Commentaires → Mot-clé, sur ces comptes. Sans cette case, la personne les voit sans pouvoir les changer.')}</span></>}</span>
    </label>
  )
}

/** Ligne d'une personne ou d'un groupe : nom et état, bouton « retirer » à droite ; réglages (niveau…) dessous. */
export function ShareRow({ lead, title, sub, controls, onRemove, removeLabel, busy }: {
  lead: ReactNode; title: ReactNode; sub?: ReactNode; controls?: ReactNode; onRemove?: () => void; removeLabel?: string; busy?: boolean
}) {
  return (
    <li style={{ display: 'block', padding: '10px 0' }}>
      <div className="row-nw" style={{ gap: 10 }}>
        {lead}
        <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
          <span className="ellipsis small strong">{title}</span>
          {sub && <span className="tiny muted">{sub}</span>}
        </span>
        {onRemove && <button type="button" className="btn btn-sm btn-ghost btn-danger icon-btn" aria-label={removeLabel} title={removeLabel} disabled={busy} onClick={onRemove}><Icon name="close" size={16} /></button>}
      </div>
      {controls && <div className="row" style={{ gap: 8, paddingLeft: 42, marginTop: 6 }}>{controls}</div>}
    </li>
  )
}

// ---------------------------------------------------------------------------
// Comptes à cocher (outils selon le nombre)
// ---------------------------------------------------------------------------

export function AccountChecklist({ accounts, picked, onChange, lockOrg }: {
  accounts: Account[]; picked: string[]; onChange: (keys: string[]) => void
  /** Comptes d'un autre espace grisés (undefined : aucun verrou). */
  lockOrg?: number | null
}) {
  const { groups, ownerOf } = useSession()
  const tools = listTools(accounts.length)
  const [platform, setPlatform] = useState<Platform | null>(null)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<string[]>([])
  const shown = filterAccounts(accounts, { platform, q })
  const plats = platformsOf(accounts)
  const locked = (a: Account) => lockOrg !== undefined && (a.org_id ?? null) !== lockOrg
  const toggle = (k: string) => onChange(picked.includes(k) ? picked.filter(x => x !== k) : [...picked, k])
  const keysOf = (list: Account[]) => list.filter(a => !locked(a)).map(accKey)
  const allOn = (list: Account[]) => { const ks = keysOf(list); return ks.length > 0 && ks.every(k => picked.includes(k)) }

  const row = (a: Account, sk = '') => {
    const k = accKey(a), off = locked(a), owner = ownerOf(a)
    return (
      <li key={sk + k} style={{ padding: '6px 0' }}>
        <label className={`check grow${off ? ' disabled' : ''}`} style={{ alignItems: 'center', paddingTop: 0, minHeight: 44 }}>
          <input type="checkbox" checked={picked.includes(k)} disabled={off} onChange={() => toggle(k)} style={{ marginTop: 0 }} />
          <Avatar src={a.avatar_url} name={a.name || a.username} platform={a.platform} size="sm" />
          <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
            <span className="ellipsis small strong">{a.name || a.username || PLATFORM_LABEL[a.platform]}</span>
            <span className="tiny muted ellipsis">{PLATFORM_LABEL[a.platform]}{owner ? ` · ${t('de {owner}', { owner })}` : ''}</span>
          </span>
        </label>
      </li>
    )
  }
  const sections = tools.sections && !q && !platform ? sectionsByGroup(shown, groups) : null

  return (
    <div className="col" style={{ gap: 8 }}>
      {tools.search && <SearchBox value={q} onChange={setQ} label={t('Rechercher un compte')} />}
      {tools.chips && plats.length > 1 && (
        <div className="chips chips-wrap" role="group" aria-label={t('Plateforme')}>
          <button type="button" className="chip" aria-pressed={!platform} onClick={() => setPlatform(null)}>{t('Toutes')}</button>
          {plats.map(p => (
            <button key={p} type="button" className="chip" aria-pressed={platform === p} onClick={() => setPlatform(platform === p ? null : p)}>
              <PlatformLogo platform={p} size={14} />{PLATFORM_LABEL[p]}
            </button>
          ))}
        </div>
      )}
      {tools.chips && !sections && shown.length > 1 && (
        <button type="button" className="linkbtn" style={{ alignSelf: 'flex-start', minHeight: 32, padding: 0 }} onClick={() => onChange(toggleAll(picked, keysOf(shown)))}>
          {allOn(shown) ? t('Tout décocher') : t('Tout cocher ({n})', { n: keysOf(shown).length })}
        </button>
      )}
      {!shown.length && <p className="small muted" style={{ margin: 0 }}>{t('Aucun compte ne correspond.')}</p>}
      {sections ? sections.map(s => {
        const isOpen = open.includes(s.key)
        const on = s.items.filter(a => picked.includes(accKey(a))).length
        return (
          <div key={s.key} className="card" style={{ padding: '6px 12px' }}>
            <div className="row-nw" style={{ gap: 8, minHeight: 44 }}>
              <input type="checkbox" aria-label={t('Tout cocher : {group}', { group: s.group?.name || t('Sans groupe') })} checked={allOn(s.items)}
                     onChange={() => onChange(toggleAll(picked, keysOf(s.items)))} style={{ width: 18, height: 18, accentColor: 'var(--primary)' }} />
              <button type="button" className="grow row-nw" aria-expanded={isOpen} onClick={() => setOpen(o => isOpen ? o.filter(x => x !== s.key) : [...o, s.key])}
                      style={{ border: 0, background: 'transparent', color: 'inherit', font: 'inherit', gap: 8, cursor: 'pointer', minHeight: 44, padding: 0, textAlign: 'left' }}>
                {s.group ? <GroupDot color={s.group.color as GroupColor | null} /> : null}
                <span className="grow strong small ellipsis">{s.group?.name || t('Sans groupe')}</span>
                <span className="tiny muted">{on ? `${on}/${s.items.length}` : s.items.length}</span>
                <Icon name={isOpen ? 'up' : 'down'} size={16} />
              </button>
            </div>
            {isOpen && <ul className="list">{s.items.map(a => row(a, s.key))}</ul>}
          </div>
        )
      }) : <ul className="list">{shown.map(a => row(a))}</ul>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// « Donner accès »
// ---------------------------------------------------------------------------

/** `initialAccounts` : comptes déjà cochés (sélection en lot de la page Comptes) ; ceux qu'on ne peut pas partager
 *  sont ignorés. */
export function GiveAccessSheet({ groupId, initialAccounts, onClose, onDone }: { groupId?: number | null; initialAccounts?: string[]; onClose: () => void; onDone: (text: string) => void }) {
  const { accounts, spaces, groups, refresh, reloadGroups } = useSession()
  const mine = (groups as ManagedGroup[]).filter(g => g.can_share)
  const shareable = useMemo(() => shareableAccounts(accounts, spaces), [accounts, spaces])
  const [mode, setMode] = useState<'accounts' | 'group'>(groupId != null && mine.some(g => g.id === groupId) ? 'group' : shareable.length ? 'accounts' : 'group')
  const [picked, setPicked] = useState<string[]>(() => {
    if (initialAccounts?.length) { const ok = new Set(shareable.map(accKey)); return initialAccounts.filter(k => ok.has(k)) }
    return shareable.length === 1 ? [accKey(shareable[0])] : []
  })
  const [gid, setGid] = useState<number | null>(groupId ?? (mine.length === 1 ? mine[0].id : null))
  const [gq, setGq] = useState('')
  const [groupName, setGroupName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<CmRole>('editor')
  const [kw, setKw] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = lockedSpace(shareable, picked)
  const shownGroups = mine.filter(g => !gq.trim() || g.name.toLowerCase().includes(gq.trim().toLowerCase()))

  const ready = isEmail(email) && (mode === 'accounts' ? picked.length > 0 : gid != null)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    if (!ready) return
    setBusy(true)
    try {
      const to = email.trim().toLowerCase()
      const r = await giveAccess(mode === 'accounts'
        ? { email: to, role, keywords: role === 'editor' && kw, accounts: picked.map(fromKey), ...(groupName.trim() ? { group_name: groupName.trim() } : {}) }
        : { email: to, role, keywords: role === 'editor' && kw, accounts: [], group_id: gid! })
      await refresh(); await reloadGroups()
      onDone(r.share?.status === 'accepted'
        ? t('{email} a maintenant le niveau « {role} » sur « {group} ».', { email: to, role: t(ROLE_NAME[role]), group: r.group.name })
        : r.invited
          ? t('Invitation envoyée à {email}. L’accès s’ouvrira quand cette personne aura créé son compte Chapote avec cette adresse, puis accepté.', { email: to })
          : t('Invitation envoyée à {email}. L’accès s’ouvrira quand cette personne l’aura acceptée.', { email: to }))
    } catch (ex) { setErr((ex as Error).message) } finally { setBusy(false) }
  }

  return (
    <Sheet title={t('Donner accès')} onClose={onClose}>
      <form className="col" style={{ gap: 16 }} onSubmit={submit}>
        <label className="field">{t('1. À qui ?')}
          <input className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} required autoFocus placeholder={t('prenom@exemple.fr')} autoCapitalize="none" autoComplete="off" aria-describedby="ga-who-hint" />
          <span className="field-hint" id="ga-who-hint">{t('La personne reçoit un e-mail et accepte l’invitation dans sa page Partage. Sans compte Chapote, elle en crée un avec cette adresse.')}</span>
        </label>
        <fieldset className="col" style={{ gap: 8 }}>
          <legend>{t('2. Sur quels comptes ?')}</legend>
          {mine.length > 0 && shareable.length > 0 && (
            <Seg<'accounts' | 'group'> label={t('Sur quels comptes ?')} value={mode} onChange={setMode}
                 options={[['accounts', t('Choisir des comptes')], ['group', t('Un groupe existant')]]} />
          )}
          {mode === 'accounts' ? (
            <>
              <AccountChecklist accounts={shareable} picked={picked} onChange={setPicked} lockOrg={lock} />
              {lock !== undefined && shareable.some(a => (a.org_id ?? null) !== lock) && (
                <p className="tiny muted" style={{ margin: 0 }}>{t('Un accès réunit les comptes d’un même propriétaire : les autres sont grisés.')}</p>
              )}
              <label className="field">{t('Nom du groupe (facultatif)')}
                <input className="input" value={groupName} maxLength={60} onChange={e => setGroupName(e.target.value)} placeholder={t('Ex. Client A, Montage')} />
                <span className="field-hint">{t('Les comptes cochés forment un groupe, que vous retrouverez dans « Mes groupes ».')}</span>
              </label>
            </>
          ) : (
            <div className="col" style={{ gap: 4 }} role="radiogroup" aria-label={t('Groupe')}>
              {mine.length >= 15 && <SearchBox value={gq} onChange={setGq} label={t('Rechercher un groupe')} />}
              {shownGroups.map(g => (
                <label key={g.id} className="check" style={{ alignItems: 'center', paddingTop: 0, minHeight: 44 }}>
                  <input type="radio" name="ga-group" checked={gid === g.id} onChange={() => setGid(g.id)} style={{ marginTop: 0 }} />
                  <GroupDot color={g.color} />
                  <span className="grow ellipsis">{g.name}</span>
                  <span className="tiny muted">{n_comptes(g.accounts.length)}</span>
                </label>
              ))}
            </div>
          )}
        </fieldset>
        <RoleChoice value={role} onChange={setRole} name="ga-role" legend={t('3. Quel niveau ?')} />
        <KeywordsCheck role={role} value={kw} onChange={setKw} />
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary grow" disabled={busy || !ready}><Icon name="users" size={16} />{t('Envoyer l’invitation')}</button>
        </div>
      </form>
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Nouveau groupe / renommer (créateur)
// ---------------------------------------------------------------------------

export function GroupEditor({ group, onClose, onSaved }: { group: ManagedGroup | null; onClose: () => void; onSaved: (g: ManagedGroup) => void }) {
  const { accounts, spaces, org: home } = useSession()
  const shareable = useMemo(() => shareableAccounts(accounts, spaces), [accounts, spaces])
  const [name, setName] = useState(group?.name || '')
  const [color, setColor] = useState<GroupColor>(group?.color || GROUP_COLORS[Math.floor(Math.random() * GROUP_COLORS.length)])
  const [picked, setPicked] = useState<string[]>([])
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = lockedSpace(shareable, picked)
  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try {
      if (group) onSaved(await updateGroup(group.org_id ?? null, group.id, { name: name.trim(), color }))
      else {
        // Un groupe vit dans l'espace de ses comptes ; sans compte coché, dans l'espace où j'agis (si je l'administre).
        const org = lock !== undefined ? lock : (spaces.find(s => s.org_id === home)?.cm_role || 'admin') === 'admin' ? home : null
        onSaved(await createGroup(org, { name: name.trim(), color, accounts: picked.map(fromKey) }))
      }
    } catch (ex) { setErr((ex as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={group ? t('Renommer le groupe') : t('Nouveau groupe')} onClose={onClose} labelledBy="ge-title">
      <form className="col" style={{ gap: 16 }} onSubmit={save}>
        <label className="field">{t('Nom')}
          <input className="input" value={name} onChange={e => setName(e.target.value)} maxLength={60} required autoFocus placeholder={t('Ex. Client A, Montage')} />
        </label>
        <fieldset>
          <legend>{t('Couleur')}</legend>
          <div className="row" style={{ gap: 6 }}>
            {GROUP_COLORS.map(c => (
              <button key={c} type="button" className="chip" aria-pressed={c === color} aria-label={t(COLOR_LABEL[c])} onClick={() => setColor(c)}
                      style={{ width: 40, padding: 0, justifyContent: 'center' }}><GroupDot color={c} /></button>
            ))}
          </div>
        </fieldset>
        {!group && (
          <fieldset className="col" style={{ gap: 6 }}>
            <legend>{t('Comptes du groupe')}{picked.length ? <span className="muted" style={{ fontWeight: 400 }}> · {picked.length > 1 ? t('{n} choisis', { n: picked.length }) : t('{n} choisi', { n: picked.length })}</span> : null}</legend>
            {shareable.length
              ? <AccountChecklist accounts={shareable} picked={picked} onChange={setPicked} lockOrg={lock} />
              : <p className="small muted" style={{ margin: 0 }}>{t('Connectez d’abord des comptes.')}</p>}
          </fieldset>
        )}
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary grow" disabled={busy || !name.trim()}>{group ? t('Enregistrer') : t('Créer le groupe')}</button>
        </div>
      </form>
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Fiche d'un groupe
// ---------------------------------------------------------------------------

export function GroupSheet({ g, onClose, onChanged }: { g: ManagedGroup; onClose: () => void; onChanged: (text?: string) => void }) {
  const { accounts, spaces, reloadGroups, refresh, config } = useSession()
  const shares = useLoad(() => getGroupShares(g.id), [g.id])
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [adding, setAdding] = useState<string[] | null>(null)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<CmRole>('editor')
  const [kw, setKw] = useState(false)
  const [linkRole, setLinkRole] = useState<CmRole>('viewer')
  const [link, setLink] = useState<InviteLink | null>(null)
  const [copied, setCopied] = useState(false)
  const byKey = new Map(accounts.map(a => [accKey(a), a]))
  const members = g.accounts.map(x => byKey.get(accKey(x))).filter(Boolean) as Account[]
  const addable = addableToGroup(accounts, spaces, g)
  const people = (shares.data || []) as GroupShare[]

  const run = async (key: string, fn: () => Promise<unknown>, done?: string) => {
    setErr(''); setOk(''); setBusy(key)
    try { await fn(); if (done) setOk(done) } catch (ex) { setErr((ex as Error).message) } finally { setBusy(null) }
  }
  const saveAccounts = (keys: string[], done: string) => run('acc', async () => {
    await updateGroup(g.org_id ?? null, g.id, { accounts: keys.map(fromKey) })
    await reloadGroups(); onChanged()
  }, done)
  const removeAccount = async (a: Account) => {
    if (!await confirmDialog({ message: t('Retirer {account} du groupe « {group} » ? Le compte reste connecté ; les personnes du groupe n’y ont plus accès.', { account: a.name || PLATFORM_LABEL[a.platform], group: g.name }), confirmLabel: t('Retirer'), danger: true })) return
    saveAccounts(g.accounts.map(accKey).filter(k => k !== accKey(a)), t('Compte retiré du groupe.'))
  }
  const connect = (p: Platform) => run(`c${p}`, async () => { const r = await startOAuthInGroup(p, g.org_id ?? null, g.id); markGroupConnect(g.id); window.location.href = r.authorize_url })
  const invite = (e: FormEvent) => {
    e.preventDefault()
    const to = email.trim().toLowerCase()
    if (!isEmail(to)) return
    run('inv', async () => {
      const s = await addGroupShare(g.id, to, role, role === 'editor' ? kw : undefined)
      setEmail(''); shares.reload(); await refresh(); onChanged()
      setOk(s.status === 'accepted' ? t('Niveau de {email} mis à jour.', { email: to }) : t('Invitation envoyée à {email}.', { email: to }))
    })
  }
  const setShareRole = (s: GroupShare, r: CmRole) => run(`r${s.id}`, async () => { await addGroupShare(g.id, s.email, r); shares.reload(); onChanged() }, t('Niveau de {email} : {role}.', { email: s.email, role: t(ROLE_NAME[r]) }))
  const setShareKeywords = (s: GroupShare, v: boolean) => run(`k${s.id}`, async () => { await addGroupShare(g.id, s.email, s.role, v); shares.reload(); onChanged() },
    v ? t('{email} peut modifier les mots-clés.', { email: s.email }) : t('{email} ne peut plus modifier les mots-clés.', { email: s.email }))
  const resend = (s: GroupShare) => run(`s${s.id}`, () => resendGroupShare(g.id, s.id), t('Invitation renvoyée à {email}.', { email: s.email }))
  const unshare = async (s: GroupShare) => {
    if (!await confirmDialog({ message: t('Retirer l’accès de {email} au groupe « {group} » ?', { email: s.email, group: g.name }), confirmLabel: t('Retirer l’accès'), danger: true })) return
    run(`x${s.id}`, async () => { await removeGroupShare(g.id, s.id); shares.reload(); onChanged() }, t('Accès retiré.'))
  }
  const makeLink = () => run('link', async () => { setLink(await createInviteLink(g.id, linkRole)); setCopied(false) })
  const revoke = () => run('revoke', async () => { await revokeInviteLinks(g.id); setLink(null) }, t('Les liens d’invitation de ce groupe ne marchent plus.'))
  const copy = async () => { if (!link) return; try { await navigator.clipboard.writeText(link.web_url); setCopied(true) } catch { setCopied(false) } }
  const remove = async () => {
    if (!await confirmDialog({ message: t('Supprimer le groupe « {group} » ? Les comptes restent connectés ; les personnes invitées sur ce groupe perdent leur accès.', { group: g.name }), confirmLabel: t('Supprimer'), danger: true })) return
    run('del', async () => { await deleteGroup(g.org_id ?? null, g.id); await reloadGroups(); onChanged(t('Groupe « {group} » supprimé.', { group: g.name })); onClose() })
  }

  if (editing) return <GroupEditor group={g} onClose={() => setEditing(false)} onSaved={async () => { setEditing(false); await reloadGroups(); onChanged() }} />

  return (
    <Sheet title={<span className="row-nw" style={{ gap: 8, minWidth: 0 }}><GroupDot color={g.color} /><span className="ellipsis">{g.name}</span></span>} onClose={onClose} labelledBy="gs-title">
      {g.can_rename && (
        <div className="row" style={{ gap: 8, marginTop: -6 }}>
          <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}><Icon name="edit" size={16} />{t('Renommer')}</button>
          <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy === 'del'} onClick={remove}><Icon name="trash" size={16} />{t('Supprimer le groupe')}</button>
        </div>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {ok && <Msg kind="ok">{ok}</Msg>}

      <section className="col" style={{ gap: 6 }} aria-labelledby="gs-acc">
        <h3 id="gs-acc" className="small strong" style={{ margin: 0 }}>{t('Comptes')} · {members.length}</h3>
        {members.length === 0 && <p className="small muted" style={{ margin: 0 }}>{t('Aucun compte dans ce groupe pour l’instant.')}</p>}
        <ul className="list">
          {members.map(a => (
            <li key={accKey(a)} style={{ padding: '8px 0' }}>
              <Avatar src={a.avatar_url} name={a.name || a.username} platform={a.platform} size="sm" />
              <span className="grow ellipsis small">{a.name || a.username || PLATFORM_LABEL[a.platform]}</span>
              {g.can_share && <button type="button" className="btn btn-sm btn-ghost" disabled={busy === 'acc'} onClick={() => removeAccount(a)}>{t('Retirer')}</button>}
            </li>
          ))}
        </ul>
        {adding ? (
          <div className="col" style={{ gap: 8 }}>
            <AccountChecklist accounts={addable} picked={adding} onChange={setAdding} />
            <div className="row-nw">
              <button type="button" className="btn btn-sm grow" onClick={() => setAdding(null)}>{t('Annuler')}</button>
              <button type="button" className="btn btn-sm btn-primary grow" disabled={!adding.length || busy === 'acc'}
                      onClick={async () => { await saveAccounts([...g.accounts.map(accKey), ...adding], t('Comptes ajoutés au groupe.')); setAdding(null) }}>
                {t('Ajouter ({n})', { n: adding.length })}
              </button>
            </div>
          </div>
        ) : (g.can_rename || g.can_share) && (
          <div className="col" style={{ gap: 6 }}>
            {g.can_rename && addable.length > 0 && <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => setAdding([])}><Icon name="plus" size={16} />{t('Ajouter des comptes')}</button>}
            {/* Créateur sans compte à ajouter (aucun autre compte dans cet espace) : le bouton « Ajouter » n'apparaissait
                pas, sans explication. On peut toujours connecter un compte directement ici : il arrive dans cet espace
                et dans ce groupe. */}
            <span className="tiny muted">{g.can_rename
              ? (addable.length > 0 ? t('Ou connectez un nouveau compte directement dans ce groupe :')
                : t('Aucun autre compte dans cet espace : connectez-en un directement dans ce groupe, il y entre tout de suite.'))
              : t('Ajouter un de vos comptes à ce groupe : connectez-le ici, il y entre tout de suite.')}</span>
            <div className="row" style={{ gap: 6 }}>
              {connectChoices(config).map(p => (
                <button key={p} type="button" className="btn btn-sm" disabled={busy === `c${p}`} onClick={() => connect(p)}>
                  <PlatformLogo platform={p} size={16} />{PLATFORM_LABEL[p]}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {g.can_share && (
        <section className="col" style={{ gap: 6 }} aria-labelledby="gs-people">
          <h3 id="gs-people" className="small strong" style={{ margin: 0 }}>{t('Personnes')} · {people.filter(s => s.status !== 'declined').length}</h3>
          {shares.error && <Msg kind="err">{shares.error}</Msg>}
          {shares.data && people.length === 0 && <p className="small muted" style={{ margin: 0 }}>{t('Personne d’autre n’a accès à ce groupe.')}</p>}
          <ul className="list">
            {people.map(s => (
              <ShareRow key={s.id} lead={<Avatar src={null} name={s.name || s.email} size="sm" />} title={s.name || s.email} sub={s.name ? `${s.email} · ${t(STATUS_NAME[s.status])}` : t(STATUS_NAME[s.status])}
                        onRemove={() => unshare(s)} removeLabel={t('Retirer {email}', { email: s.email })} busy={busy === `x${s.id}`}
                        controls={<>
                          <RoleSelect value={s.role} label={t('Niveau de {email}', { email: s.email })} disabled={busy === `r${s.id}` || s.status === 'declined'} onChange={r => setShareRole(s, r)} />
                          <KeywordsCheck compact role={s.role} value={!!s.keywords} disabled={busy === `k${s.id}` || s.status === 'declined'} onChange={v => setShareKeywords(s, v)} />
                          {s.status === 'pending' && <button type="button" className="btn btn-sm btn-ghost" disabled={busy === `s${s.id}`} onClick={() => resend(s)}>{t('Renvoyer')}</button>}
                        </>} />
            ))}
          </ul>
          <form className="col" style={{ gap: 8 }} onSubmit={invite} aria-label={t('Inviter quelqu’un')}>
            <label className="field">{t('Inviter quelqu’un')}
              <input className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder={t('prenom@exemple.fr')} autoCapitalize="none" autoComplete="off" />
            </label>
            <div className="row-nw" style={{ gap: 8 }}>
              <RoleSelect value={role} onChange={setRole} label={t('Niveau')} />
              <button className="btn btn-primary grow" disabled={busy === 'inv' || !isEmail(email)}>{t('Inviter')}</button>
            </div>
            <KeywordsCheck role={role} value={kw} onChange={setKw} />
            <RightsNote />
          </form>
          <details className="small">
            <summary style={{ cursor: 'pointer', fontWeight: 600 }}>{t('Inviter par un lien')}</summary>
            <div className="col" style={{ gap: 8, marginTop: 8 }}>
              <p className="tiny muted" style={{ margin: 0 }}>{t('À envoyer par message. Valable 7 jours : toute personne qui a le lien peut rejoindre ce groupe avec le niveau choisi.')}</p>
              <div className="row" style={{ gap: 8 }}>
                <RoleSelect value={linkRole} onChange={setLinkRole} label={t('Niveau donné par le lien')} />
                <button type="button" className="btn btn-sm" disabled={busy === 'link'} onClick={makeLink}><Icon name="link" size={16} />{t('Créer un lien')}</button>
              </div>
              {link && (
                <div className="row-nw" style={{ gap: 8 }}>
                  <input className="input" readOnly value={link.web_url} aria-label={t('Lien d’invitation')} onFocus={e => e.currentTarget.select()} style={{ minHeight: 40, fontSize: 14 }} />
                  <button type="button" className="btn btn-sm" onClick={copy}>{copied ? t('Copié') : t('Copier')}</button>
                </div>
              )}
              <button type="button" className="linkbtn muted" style={{ alignSelf: 'flex-start' }} disabled={busy === 'revoke'} onClick={revoke}>{t('Désactiver les liens de ce groupe')}</button>
            </div>
          </details>
        </section>
      )}
    </Sheet>
  )
}
