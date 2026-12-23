// Groupes et accès, pour les pages Partage et Mes réseaux › Groupes (où l'on crée, modifie et partage un groupe) :
// - « Donner accès » (action principale) : comptes cochés ou groupe existant, e-mail, niveau expliqué ;
// - fiche d'un groupe : photo, titre, description, ses comptes (ajouter les miens, en retirer), ses membres (niveau,
//   renvoyer, retirer), inviter par e-mail ou par lien ; modifier / supprimer pour sa propriétaire seulement ;
// - créer un groupe (pour ranger des comptes, sans forcément le partager) : photo et titre du premier compte proposés.
// Partager = ajouter quelqu'un à un groupe : pas de partage d'un compte seul.
// Règles : ./groups-logic.ts et ../core/groups.ts (communes avec l'app).
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { PLATFORM_LABEL, type Account, type CmRole, type GroupColor, type Platform } from '../../../lib/api'
import { addGroupShare, createGroup, deleteGroup, getGroupShares, GROUP_COLORS, removeGroupShare, updateGroup, uploadGroupAvatar, type GroupShare } from './api'
import {
  createInviteLink, giveAccess, resendGroupShare, revokeInviteLinks, startOAuthInGroup, type InviteLink, type ManagedGroup, type SharePerson,
} from './api'
import { useLoad, useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import {
  accKey, addableToGroup, filterAccounts, fromKey, listTools, markGroupConnect, peopleByGroup, platformsOf, RESERVED, ROLE_NAME, ROLES,
  sectionsByGroup, shareableAccounts, STATUS_NAME, toggleAll,
} from './groups-logic'
import { SearchBox } from '../../../ui/list'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Avatar, GroupDot, Icon, Msg, Seg, Sheet } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { connectChoices } from '../accounts'
import { GroupAvatar } from '../../../ui/GroupAvatar'
import {
  avatarProblem, defaultGroupName, drawerOf, firstPicked, followName, GROUP_AVATAR_TYPES, GROUP_DESCRIPTION_MAX, GROUP_NAME_MAX, groupPatch, hasOwnGroupPhoto, shareableGroups,
} from '../../../core/socle/groups.ts'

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
        {!compact && <><br /><span className="muted tiny">{t('Réponses automatiques de l’onglet Mots‑clés de Community Manager, sur ces comptes. Sans cette case, la personne les voit sans pouvoir les changer.')}</span></>}</span>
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

export function AccountChecklist({ accounts, picked, onChange }: { accounts: Account[]; picked: string[]; onChange: (keys: string[]) => void }) {
  const { groups, ownerOf } = useSession()
  const tools = listTools(accounts.length)
  const [platform, setPlatform] = useState<Platform | null>(null)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<string[]>([])
  const shown = filterAccounts(accounts, { platform, q })
  const plats = platformsOf(accounts)
  const toggle = (k: string) => onChange(picked.includes(k) ? picked.filter(x => x !== k) : [...picked, k])
  const keysOf = (list: Account[]) => list.map(accKey)
  const allOn = (list: Account[]) => { const ks = keysOf(list); return ks.length > 0 && ks.every(k => picked.includes(k)) }

  const row = (a: Account, sk = '') => {
    const k = accKey(a), owner = ownerOf(a)
    return (
      <li key={sk + k} style={{ padding: '6px 0' }}>
        <label className="check grow" style={{ alignItems: 'center', paddingTop: 0, minHeight: 44 }}>
          <input type="checkbox" checked={picked.includes(k)} onChange={() => toggle(k)} style={{ marginTop: 0 }} />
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
                {s.group ? <GroupAvatar group={s.group} /> : null}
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
// « Donner accès » : à des groupes, ou à un nouveau groupe fait de mes comptes
// ---------------------------------------------------------------------------

/** Groupes à cocher (photo, titre, nombre de comptes). */
function GroupChecklist({ groups, picked, onChange }: { groups: ManagedGroup[]; picked: number[]; onChange: (ids: number[]) => void }) {
  const [q, setQ] = useState('')
  const shown = groups.filter(g => !q.trim() || g.name.toLowerCase().includes(q.trim().toLowerCase()))
  return (
    <div className="col" style={{ gap: 4 }} role="group" aria-label={t('Groupes')}>
      {groups.length >= 15 && <SearchBox value={q} onChange={setQ} label={t('Rechercher un groupe')} />}
      {shown.map(g => (
        <label key={g.id} className="check" style={{ alignItems: 'center', paddingTop: 0, minHeight: 44 }}>
          <input type="checkbox" checked={picked.includes(g.id)} style={{ marginTop: 0 }}
                 onChange={() => onChange(picked.includes(g.id) ? picked.filter(x => x !== g.id) : [...picked, g.id])} />
          <GroupAvatar group={g} size={28} />
          <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
            <span className="ellipsis">{g.name}</span>
            {g.description && <span className="tiny muted ellipsis">{g.description}</span>}
          </span>
          <span className="tiny muted">{n_comptes(g.accounts.length)}</span>
        </label>
      ))}
    </div>
  )
}

/** `initialAccounts` : comptes déjà cochés (sélection en lot de la page Comptes) : on part sur un nouveau groupe fait
 *  de ces comptes (ceux qu'on ne peut pas partager sont ignorés). `groupId` : groupe déjà choisi. */
export function GiveAccessSheet({ groupId, initialAccounts, onClose, onDone }: { groupId?: number | null; initialAccounts?: string[]; onClose: () => void; onDone: (text: string) => void }) {
  const { accounts, groups, refresh, reloadGroups } = useSession()
  const mine = useMemo(() => shareableGroups(groups as ManagedGroup[]), [groups])
  const shareable = useMemo(() => shareableAccounts(accounts), [accounts])
  const fromAccounts = !!initialAccounts?.length && shareable.length > 0
  const [mode, setMode] = useState<'group' | 'new'>(!fromAccounts && mine.length ? 'group' : 'new')
  const [gids, setGids] = useState<number[]>(() => groupId != null && mine.some(g => g.id === groupId) ? [groupId] : mine.length === 1 ? [mine[0].id] : [])
  const [picked, setPicked] = useState<string[]>(() => {
    if (initialAccounts?.length) { const ok = new Set(shareable.map(accKey)); return initialAccounts.filter(k => ok.has(k)) }
    return shareable.length === 1 ? [accKey(shareable[0])] : []
  })
  const [name, setName] = useState(() => defaultGroupName(firstPicked(shareable, picked)))
  const [proposed, setProposed] = useState(name)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<CmRole>('editor')
  const [kw, setKw] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const pick = (keys: string[]) => {
    setPicked(keys)
    const f = followName(name, proposed, firstPicked(shareable, keys)); setName(f.name); setProposed(f.proposed)
  }

  const ready = isEmail(email) && (mode === 'new' ? picked.length > 0 && name.trim().length > 0 : gids.length > 0)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    if (!ready) return
    setBusy(true)
    try {
      const to = email.trim().toLowerCase()
      const base = { email: to, role, keywords: role === 'editor' && kw }
      const results = mode === 'new'
        ? [await giveAccess({ ...base, accounts: picked.map(fromKey), group_name: name.trim() })]
        : []
      if (mode === 'group') for (const id of gids) results.push(await giveAccess({ ...base, accounts: [], group_id: id }))
      await refresh(); await reloadGroups()
      const r = results.at(-1)
      const where = results.length > 1 ? t('{n} groupes', { n: results.length }) : `« ${r?.group.name} »`
      onDone(results.every(x => x.share?.status === 'accepted')
        ? t('{email} a maintenant le niveau « {role} » sur {where}.', { email: to, role: t(ROLE_NAME[role]), where })
        : results.some(x => x.invited)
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
          <legend>{t('2. Sur quels groupes ?')}</legend>
          <p className="tiny muted" style={{ margin: 0 }}>{t('On partage un groupe : la personne en devient membre et voit tous ses comptes, y compris ceux ajoutés plus tard.')}</p>
          {mine.length > 0 && shareable.length > 0 && (
            <Seg<'group' | 'new'> label={t('Sur quels groupes ?')} value={mode} onChange={setMode}
                 options={[['group', t('Des groupes existants')], ['new', t('Nouveau groupe')]]} />
          )}
          {mode === 'group' ? <GroupChecklist groups={mine} picked={gids} onChange={setGids} /> : (
            <>
              <AccountChecklist accounts={shareable} picked={picked} onChange={pick} />
              <div className="row-nw" style={{ gap: 10, alignItems: 'flex-end' }}>
                <GroupAvatar size={44} group={{ name: name || '?', color: null, accounts: picked.map(k => { const r = fromKey(k); return { platform: r.platform, id: r.account_id } }) }} />
                <label className="field grow">{t('Titre du groupe')}
                  <input className="input" value={name} maxLength={GROUP_NAME_MAX} required onChange={e => setName(e.target.value)} placeholder={t('Ex. Client A, Montage')} />
                </label>
              </div>
              <span className="field-hint">{t('Photo et titre du premier compte coché, proposés par défaut : vous les changerez dans « Mes groupes ».')}</span>
            </>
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
// Nouveau groupe / modifier (photo, titre, description, couleur ; sa propriétaire seulement)
// ---------------------------------------------------------------------------

/** Photo choisie dans l'éditeur : garder, revenir à celle du premier compte, ou une image à envoyer. */
type PhotoChoice = { kind: 'keep' } | { kind: 'reset' } | { kind: 'file'; file: File; url: string }

/** `initialAccounts` : nouveau groupe créé depuis un compte (fiche du compte) : ce compte est coché, et son nom et sa
 *  photo sont proposés pour le groupe. */
export function GroupEditor({ group, initialAccounts, onClose, onSaved }: { group: ManagedGroup | null; initialAccounts?: string[]; onClose: () => void; onSaved: (g: ManagedGroup) => void }) {
  const { accounts, reloadGroups } = useSession()
  const shareable = useMemo(() => shareableAccounts(accounts), [accounts])
  const start = useMemo(() => (initialAccounts || []).filter(k => shareable.some(a => accKey(a) === k)), []) // eslint-disable-line react-hooks/exhaustive-deps -- calculé une fois à l'ouverture : ne sert qu'aux valeurs initiales des useState qui suivent
  // Groupe créé ici mais dont la photo n'a pas pu partir : l'éditeur passe en modification de CE groupe (un nouveau
  // clic renvoie la photo au lieu de créer un deuxième groupe identique).
  const [created, setCreated] = useState<ManagedGroup | null>(null)
  const cur = group ?? created
  const [name, setName] = useState(group?.name || defaultGroupName(firstPicked(shareable, start)))
  const [proposed, setProposed] = useState(group ? '' : defaultGroupName(firstPicked(shareable, start)))
  const [description, setDescription] = useState(group?.description || '')
  const [color, setColor] = useState<GroupColor>(() => group?.color || GROUP_COLORS[Math.floor(Math.random() * GROUP_COLORS.length)])
  const [photo, setPhoto] = useState<PhotoChoice>({ kind: 'keep' })
  const [picked, setPicked] = useState<string[]>(start)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  useEffect(() => () => { if (photo.kind === 'file') URL.revokeObjectURL(photo.url) }, [photo])
  const pick = (keys: string[]) => {
    setPicked(keys)
    const f = followName(name, proposed, firstPicked(shareable, keys)); setName(f.name); setProposed(f.proposed)
  }
  const choose = (f: File | null | undefined) => {
    if (!f) return
    const why = avatarProblem(f)
    if (why) { setErr(why === 'size' ? t('Image trop lourde : 2 Mo au plus.') : t('Format refusé : choisissez une image PNG, JPEG ou WebP.')); return }
    setErr(''); setPhoto({ kind: 'file', file: f, url: URL.createObjectURL(f) })
  }
  // Aperçu : l'image choisie, sinon la photo actuelle (ou celle du premier compte), sinon les initiales.
  const members = cur ? cur.accounts : picked.map(k => { const r = fromKey(k); return { platform: r.platform, id: r.account_id } })
  const preview = { name: name || '?', color, accounts: members, avatar_url: photo.kind === 'reset' ? null : cur?.avatar_url ?? null }
  // Photo propre au groupe (envoyée) : on peut revenir à celle du premier compte, que le serveur reprend par défaut.
  // Une copie de la photo du compte faite par le serveur n'en est pas une (core/socle/groups.ts, hasOwnGroupPhoto).
  const hasOwnPhoto = photo.kind === 'file' || (photo.kind === 'keep' && hasOwnGroupPhoto(cur))

  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try {
      let g: ManagedGroup
      if (cur) {
        const body = groupPatch(cur, { name, description, color, photo: photo.kind === 'reset' ? 'reset' : 'keep' })
        g = Object.keys(body).length ? { ...cur, ...await updateGroup(cur.org_id ?? null, cur.id, body) } : cur
        if (created) setCreated(g)
      } else {
        // Un nouveau groupe est toujours à moi (mes comptes cochés, ou vide).
        g = await createGroup(drawerOf(shareable, picked), { name: name.trim(), color, description: description.trim() || undefined, accounts: picked.map(fromKey) })
      }
      if (photo.kind === 'file') {
        try { g = { ...g, ...await uploadGroupAvatar(g.id, photo.file) } }
        catch (ex) {
          // Le groupe existe : il apparaît dans les listes, et l'éditeur passe en modification (nouvel essai de la photo).
          if (!cur) { setCreated(g); reloadGroups().catch(() => {}) }
          setErr(t('Groupe enregistré, mais la photo n’a pas pu être envoyée : {error}', { error: (ex as Error).message })); setBusy(false); return
        }
      }
      onSaved(g)
    } catch (ex) { setErr((ex as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={cur ? t('Modifier le groupe') : t('Nouveau groupe')} onClose={onClose} labelledBy="ge-title">
      <form className="col" style={{ gap: 16 }} onSubmit={save}>
        <fieldset className="col" style={{ gap: 8 }}>
          <legend>{t('Photo du groupe')}</legend>
          <div className="row" style={{ gap: 12, alignItems: 'center' }}>
            <GroupAvatar group={preview} size={64} uri={photo.kind === 'file' ? photo.url : null} />
            <div className="col" style={{ gap: 6, flex: '1 1 180px' }}>
              <div className="row" style={{ gap: 6 }}>
                <button type="button" className="btn btn-sm" onClick={() => fileRef.current?.click()}><Icon name="edit" size={16} />{t('Changer la photo')}</button>
                {hasOwnPhoto && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPhoto(hasOwnGroupPhoto(cur) ? { kind: 'reset' } : { kind: 'keep' })}>{t('Reprendre la photo du compte')}</button>}
              </div>
              <span className="field-hint">{t('Par défaut, la photo du premier compte du groupe. PNG, JPEG ou WebP, 2 Mo au plus.')}</span>
            </div>
          </div>
          <input ref={fileRef} type="file" accept={GROUP_AVATAR_TYPES.join(',')} className="sr-only" tabIndex={-1} aria-hidden="true"
                 onChange={e => { choose(e.target.files?.[0]); e.target.value = '' }} />
        </fieldset>
        <label className="field">{t('Titre')}
          <input className="input" value={name} onChange={e => setName(e.target.value)} maxLength={GROUP_NAME_MAX} required autoFocus placeholder={t('Ex. Client A, Montage')} />
          {!cur && <span className="field-hint">{t('Proposé d’après le premier compte coché ; changez-le si besoin.')}</span>}
        </label>
        <label className="field">{t('Description (facultatif)')}
          <textarea className="textarea" rows={3} value={description} maxLength={GROUP_DESCRIPTION_MAX} onChange={e => setDescription(e.target.value)}
                    placeholder={t('Ex. Comptes du client A, vidéos montées par Léa')} />
          <span className="field-hint">{t('{n} / {max} caractères. Visible par les membres du groupe.', { n: description.length, max: GROUP_DESCRIPTION_MAX })}</span>
        </label>
        <fieldset>
          <legend>{t('Couleur (sans photo)')}</legend>
          <div className="row" style={{ gap: 6 }}>
            {GROUP_COLORS.map(c => (
              <button key={c} type="button" className="chip" aria-pressed={c === color} aria-label={t(COLOR_LABEL[c])} onClick={() => setColor(c)}
                      style={{ width: 40, padding: 0, justifyContent: 'center' }}><GroupDot color={c} /></button>
            ))}
          </div>
        </fieldset>
        {!cur && (
          <fieldset className="col" style={{ gap: 6 }}>
            <legend>{t('Comptes du groupe')}{picked.length ? <span className="muted" style={{ fontWeight: 400 }}> · {picked.length > 1 ? t('{n} choisis', { n: picked.length }) : t('{n} choisi', { n: picked.length })}</span> : null}</legend>
            {shareable.length
              ? <AccountChecklist accounts={shareable} picked={picked} onChange={pick} />
              : <p className="small muted" style={{ margin: 0 }}>{t('Connectez d’abord des comptes.')}</p>}
          </fieldset>
        )}
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary grow" disabled={busy || !name.trim()}>{cur ? t('Enregistrer') : t('Créer le groupe')}</button>
        </div>
      </form>
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Fiche d'un groupe
// ---------------------------------------------------------------------------

export function GroupSheet({ g, onClose, onChanged }: { g: ManagedGroup; onClose: () => void; onChanged: (text?: string) => void }) {
  const { accounts, reloadGroups, refresh, config, ownerOf } = useSession()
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
  const addable = addableToGroup(accounts, g)
  const owner = ownerOf(g)          // groupe d'une autre personne dont je suis admin : son nom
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
    <Sheet title={<span className="row-nw" style={{ gap: 10, minWidth: 0 }}><GroupAvatar group={g} size={32} /><span className="ellipsis">{g.name}</span></span>} onClose={onClose} labelledBy="gs-title">
      {(g.description || owner) && (
        <p className="small muted" style={{ margin: '-6px 0 0', whiteSpace: 'pre-line' }}>
          {owner ? t('Groupe de {owner}', { owner }) : null}{owner && g.description ? ' · ' : ''}{g.description}
        </p>
      )}
      {g.can_rename && (
        <div className="row" style={{ gap: 8, marginTop: -6 }}>
          <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}><Icon name="edit" size={16} />{t('Modifier')}</button>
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
            {/* Propriétaire sans compte à ajouter : le bouton « Ajouter » n'apparaissait pas, sans explication. On peut
                toujours connecter un compte directement ici : il entre dans ce groupe. Admin d'un groupe d'une autre
                personne : le compte connecté ici appartient à cette personne (son Drive reçoit les vidéos). */}
            <span className="tiny muted">{g.can_rename
              ? (addable.length > 0 ? t('Ou connectez un nouveau compte directement dans ce groupe :')
                : t('Aucun autre de vos comptes à ajouter : connectez-en un directement dans ce groupe, il y entre tout de suite.'))
              : t('Connecter un nouveau compte dans ce groupe : il appartiendra à {owner}, dont le Drive recevra les vidéos.', { owner: owner || t('la personne à qui est le groupe') })}</span>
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

// ---------------------------------------------------------------------------
// Mes groupes
// ---------------------------------------------------------------------------

export function GroupsView({ groups, people, canCreate, onOpen, onCreate }: { groups: ManagedGroup[]; people: SharePerson[]; canCreate: boolean; onOpen: (g: ManagedGroup) => void; onCreate: () => void }) {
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
