// Briques de l'écran Partage (comme cm/src/components/groups.tsx) : niveaux expliqués, comptes à cocher (outils selon
// le nombre), « Donner accès », créer / renommer un groupe, fiche d'un groupe, fiche d'une personne.
// Une seule feuille ouverte à la fois (Modal) : renommer remplace la fiche du groupe au lieu de s'y empiler.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Share as RNShare, View } from 'react-native'
import {
  createGroup, createInviteLink, deleteGroup, GROUP_COLORS, openAuthorize, PLATFORM_LABEL, revokeInviteLinks, updateGroup,
  type Account, type CmRole, type GroupColor, type Platform,
} from '../../lib/api'
import {
  getShares, giveAccess, putShare, removeEverywhere, removeShare, resendPerson, resendShare, setPersonRole, startOAuthInGroup,
  type ManagedGroup, type SharePerson, type Share,
} from '../../lib/api-partage'
import { useSession } from '../../lib/session'
import { t } from '../../lib/i18n'
import { showDialog } from '../../ui/dialog'
import { Avatar, Button, Chip, Field, GroupDot, Label, Msg, PlatformLogo, Row, SearchField, Sheet, Seg, Skeleton, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { Choice, Fold, Select } from '../library/ui'
import {
  accKey, addableToGroup, filterAccounts, fromKey, hasPending, listTools, lockedSpace, platformsOf, RESERVED, ROLE_NAME, ROLES,
  sectionsByGroup, shareableAccounts, STATUS_NAME, toggleAll,
} from './logic'
import { offeredPlatforms, SECTION_PAGE } from '../accounts/logic'

export const COLOR_LABEL: Record<GroupColor, string> = { blue: 'Bleu', orange: 'Orange', green: 'Vert', purple: 'Violet', pink: 'Rose', teal: 'Turquoise', amber: 'Ambre', slate: 'Gris',
  red: 'Rouge', indigo: 'Indigo', cyan: 'Cyan', lime: 'Citron vert', rose: 'Framboise', sky: 'Ciel', emerald: 'Émeraude', brown: 'Marron' }
export const nComptes = (n: number) => (n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n }))
const isEmail = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim())
const confirm = (title: string, message: string, action: string, run: () => void) =>
  showDialog(title, message, [{ text: t('Annuler'), style: 'cancel' }, { text: action, style: 'destructive', onPress: run }])

// ---------------------------------------------------------------------------
// Niveaux
// ---------------------------------------------------------------------------

export function RightsNote() {
  return (
    <Fold title={t('Ce qui reste à vous')}>
      <Txt small muted>• {t('Le niveau ne vaut que pour les comptes partagés : vos autres comptes restent invisibles.')}</Txt>
      {RESERVED.map(r => <Txt key={r} small muted>• {t(r)}</Txt>)}
    </Fold>
  )
}

export function RoleChoice({ value, onChange, label }: { value: CmRole; onChange: (r: CmRole) => void; label: string }) {
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label}>
      <Label>{label}</Label>
      {ROLES.map(([v, l, d]) => <Choice key={v} radio label={t(l)} hint={t(d)} checked={value === v} onPress={() => onChange(v)} />)}
      <RightsNote />
    </View>
  )
}

export function RoleSelect({ value, onChange, label, disabled, noAdmin }: { value: CmRole; onChange: (r: CmRole) => void; label: string; disabled?: boolean; noAdmin?: boolean }) {
  return <Select<CmRole> label={label} value={value} disabled={disabled} onChange={onChange}
    options={ROLES.filter(([v]) => !noAdmin || v !== 'admin' || value === 'admin').map(([v, l]) => [v, t(l)] as [CmRole, string])} />
}

/** « Peut modifier les mots-clés » (réponses automatiques) : en plus de « Peut publier » ; inclus en Admin, jamais
 * en Lecture seule (comme le site, cm/src/components/groups.tsx). */
export function KeywordsCheck({ role, value, onChange, disabled, compact }: { role: CmRole; value: boolean; onChange: (v: boolean) => void; disabled?: boolean; compact?: boolean }) {
  if (role === 'viewer') return null
  const admin = role === 'admin'
  return <Choice label={t('Peut modifier les mots-clés') + (admin ? ` · ${t('inclus en Admin')}` : '')} checked={admin || value} disabled={disabled || admin}
    hint={compact ? undefined : t('Réponses automatiques de l’onglet Commentaires → Mot-clé, sur ces comptes. Sans cette case, la personne les voit sans pouvoir les changer.')}
    onPress={() => onChange(!value)} />
}

/** Ligne d'une personne ou d'un groupe : nom, état, réglages dessous, « retirer » à droite. */
export function ShareRow({ lead, title, sub, children, onRemove, removeLabel }: { lead: ReactNode; title: string; sub?: string; children?: ReactNode; onRemove?: () => void; removeLabel?: string }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: space.sm, paddingVertical: space.sm, borderTopWidth: 1, borderColor: c.border }}>
      <Row gap={space.md}>
        {lead}
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold numberOfLines={1}>{title}</Txt>
          {sub ? <Txt small muted numberOfLines={1}>{sub}</Txt> : null}
        </View>
        {onRemove ? <Button small kind="danger" icon="close" accessibilityLabel={removeLabel} onPress={onRemove} /> : null}
      </Row>
      {children}
    </View>
  )
}

// ---------------------------------------------------------------------------
// Comptes à cocher
// ---------------------------------------------------------------------------

export function AccountChecklist({ accounts, picked, onChange, lockOrg }: { accounts: Account[]; picked: string[]; onChange: (k: string[]) => void; lockOrg?: number | null }) {
  const { groups } = useSession()
  const tools = listTools(accounts.length)
  const [platform, setPlatform] = useState<Platform | null>(null)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<string[]>([])
  const shown = filterAccounts(accounts, { platform, q })
  const locked = (a: Account) => lockOrg !== undefined && (a.org_id ?? null) !== lockOrg
  const keysOf = (list: Account[]) => list.filter(a => !locked(a)).map(accKey)
  const allOn = (list: Account[]) => { const ks = keysOf(list); return ks.length > 0 && ks.every(k => picked.includes(k)) }
  const toggle = (k: string) => onChange(picked.includes(k) ? picked.filter(x => x !== k) : [...picked, k])
  const row = (a: Account, sk = '') => (
    <Choice key={sk + accKey(a)} label={a.name || a.username || PLATFORM_LABEL[a.platform]} checked={picked.includes(accKey(a))} disabled={locked(a)}
      onPress={() => toggle(accKey(a))} left={<Avatar src={a.avatar_url} name={a.name || a.username} platform={a.platform} size={32} />} />
  )
  const sections = tools.sections && !q && !platform ? sectionsByGroup(shown, groups) : null
  const plats = platformsOf(accounts)
  // Rendu par tranches de 50 (liste filtrée, ou section ouverte), comme Comptes ; « Tout cocher » et la case d'une
  // section valent toujours pour toute la liste, pas seulement ce qui est affiché.
  const [limit, setLimit] = useState<Record<string, number>>({})
  useEffect(() => { setLimit(l => ({ ...l, flat: SECTION_PAGE })) }, [q, platform])
  const paged = (key: string, list: Account[], sk = '') => {
    const max = limit[key] ?? SECTION_PAGE
    return (
      <>
        {list.slice(0, max).map(a => row(a, sk))}
        {list.length > max ? <Button small kind="ghost" style={{ alignSelf: 'flex-start' }} title={t('Afficher {n} de plus', { n: Math.min(SECTION_PAGE, list.length - max) })}
          onPress={() => setLimit(l => ({ ...l, [key]: max + SECTION_PAGE }))} /> : null}
      </>
    )
  }
  return (
    <View style={{ gap: space.sm }}>
      {tools.search ? <SearchField value={q} onChangeText={setQ} placeholder={t('Rechercher un compte')} /> : null}
      {tools.chips && plats.length > 1 ? (
        <Row wrap>
          <Chip label={t('Toutes')} selected={!platform} onPress={() => setPlatform(null)} />
          {plats.map(p => <Chip key={p} label={PLATFORM_LABEL[p]} selected={platform === p} left={<PlatformLogo platform={p} size={14} />} onPress={() => setPlatform(platform === p ? null : p)} />)}
        </Row>
      ) : null}
      {tools.chips && !sections && shown.length > 1 ? (
        <Button small kind="ghost" style={{ alignSelf: 'flex-start' }} title={allOn(shown) ? t('Tout décocher') : t('Tout cocher ({n})', { n: keysOf(shown).length })}
          onPress={() => onChange(toggleAll(picked, keysOf(shown)))} />
      ) : null}
      {!shown.length ? <Txt small muted>{t('Aucun compte ne correspond.')}</Txt> : null}
      {sections ? sections.map(s => {
        const isOpen = open.includes(s.key)
        const on = s.items.filter(a => picked.includes(accKey(a))).length
        const name = s.group?.name || t('Sans groupe')
        return (
          <View key={s.key}>
            <Choice label={`${name} · ${on ? `${on}/${s.items.length}` : s.items.length}`} checked={allOn(s.items)}
              left={s.group ? <GroupDot color={s.group.color as GroupColor | null} /> : undefined} onPress={() => onChange(toggleAll(picked, keysOf(s.items)))} />
            <Button small kind="ghost" style={{ alignSelf: 'flex-start' }} title={isOpen ? t('Masquer') : t('Voir les comptes')}
              onPress={() => setOpen(o => isOpen ? o.filter(x => x !== s.key) : [...o, s.key])} />
            {isOpen ? <View style={{ paddingLeft: space.lg }}>{paged(s.key, s.items, s.key)}</View> : null}
          </View>
        )
      }) : paged('flat', shown)}
    </View>
  )
}

// ---------------------------------------------------------------------------
// « Donner accès »
// ---------------------------------------------------------------------------

/** `initialAccounts` : comptes déjà cochés (sélection en lot de Comptes) ; ceux qu'on ne peut pas partager sont ignorés. */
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
  const [groupName, setGroupName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<CmRole>('editor')
  const [kw, setKw] = useState(false)
  const [err, setErr] = useState('')
  const lock = lockedSpace(shareable, picked)
  const ready = isEmail(email) && (mode === 'accounts' ? picked.length > 0 : gid != null)
  const submit = async () => {
    setErr('')
    const to = email.trim().toLowerCase()
    try {
      const r = await giveAccess(mode === 'accounts'
        ? { email: to, role, keywords: role === 'editor' && kw, accounts: picked.map(fromKey), ...(groupName.trim() ? { group_name: groupName.trim() } : {}) }
        : { email: to, role, keywords: role === 'editor' && kw, accounts: [], group_id: gid! })
      await refresh(); await reloadGroups()
      onDone(r.share?.status === 'accepted'
        ? t('{email} a maintenant le niveau « {role} » sur « {group} ».', { email: to, role: t(ROLE_NAME[role]), group: r.group.name })
        : r.invited
          ? t('Invitation envoyée à {email}. L’accès s’ouvrira quand cette personne aura créé son compte Chapote avec cette adresse, puis accepté.', { email: to })
          : t('Invitation envoyée à {email}. L’accès s’ouvrira quand cette personne l’aura acceptée.', { email: to }))
    } catch (e) { setErr((e as Error).message) }
  }
  return (
    <Sheet visible title={t('Donner accès')} onClose={onClose}
      footer={<Row gap={space.sm}><Button title={t('Annuler')} onPress={onClose} flex /><Button kind="primary" title={t('Envoyer l’invitation')} disabled={!ready} onPress={submit} flex /></Row>}>
      <Field label={t('1. À qui ?')} value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false}
        placeholder={t('prenom@exemple.fr')} hint={t('La personne reçoit un e-mail et accepte l’invitation dans sa page Partage. Sans compte Chapote, elle en crée un avec cette adresse.')} />
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('2. Sur quels comptes ?')}</Txt>
        {mine.length > 0 && shareable.length > 0 ? (
          <Seg<'accounts' | 'group'> label={t('Sur quels comptes ?')} value={mode} onChange={setMode}
            options={[['accounts', t('Choisir des comptes')], ['group', t('Un groupe existant')]]} />
        ) : null}
        {mode === 'accounts' ? (
          <>
            <AccountChecklist accounts={shareable} picked={picked} onChange={setPicked} lockOrg={lock} />
            {lock !== undefined && shareable.some(a => (a.org_id ?? null) !== lock) ? <Txt small muted>{t('Un accès réunit les comptes d’un même propriétaire : les autres sont grisés.')}</Txt> : null}
            <Field label={t('Nom du groupe (facultatif)')} value={groupName} onChangeText={setGroupName} maxLength={60} placeholder={t('Ex. Client A, Montage')}
              hint={t('Les comptes cochés forment un groupe, que vous retrouverez dans « Mes groupes ».')} />
          </>
        ) : (
          <View accessibilityRole="radiogroup" accessibilityLabel={t('Groupe')}>
            {mine.map(g => <Choice key={g.id} radio label={g.name} hint={nComptes(g.accounts.length)} checked={gid === g.id} left={<GroupDot color={g.color} />} onPress={() => setGid(g.id)} />)}
          </View>
        )}
      </View>
      <RoleChoice value={role} onChange={setRole} label={t('3. Quel niveau ?')} />
      <KeywordsCheck role={role} value={kw} onChange={setKw} />
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Créer / renommer un groupe
// ---------------------------------------------------------------------------

export function GroupEditor({ group, onClose, onSaved }: { group: ManagedGroup | null; onClose: () => void; onSaved: (g: { id: number; name: string }) => void }) {
  const { accounts, spaces, org: home } = useSession()
  const shareable = useMemo(() => shareableAccounts(accounts, spaces), [accounts, spaces])
  const [name, setName] = useState(group?.name || '')
  const [color, setColor] = useState<GroupColor>(group?.color || GROUP_COLORS[Math.floor(Math.random() * GROUP_COLORS.length)])
  const [picked, setPicked] = useState<string[]>([])
  const [err, setErr] = useState('')
  const lock = lockedSpace(shareable, picked)
  const save = async () => {
    setErr('')
    try {
      if (group) onSaved(await updateGroup(group.org_id, group.id, { name: name.trim(), color }))
      else {
        const org = lock !== undefined ? lock : (spaces.find(s => s.org_id === home)?.cm_role || 'admin') === 'admin' ? home : null
        onSaved(await createGroup(org, { name: name.trim(), color, accounts: picked.map(fromKey) }))
      }
    } catch (e) { setErr((e as Error).message) }
  }
  return (
    <Sheet visible title={group ? t('Renommer le groupe') : t('Nouveau groupe')} onClose={onClose}
      footer={<Row gap={space.sm}><Button title={t('Annuler')} onPress={onClose} flex /><Button kind="primary" title={group ? t('Enregistrer') : t('Créer le groupe')} disabled={!name.trim()} onPress={save} flex /></Row>}>
      <Field label={t('Nom')} value={name} onChangeText={setName} maxLength={60} placeholder={t('Ex. Client A, Montage')} />
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Couleur · {couleur}', { couleur: t(COLOR_LABEL[color]) })}</Txt>
        <Row wrap>
          {GROUP_COLORS.map(k => <Chip key={k} label="" selected={k === color} left={<GroupDot color={k} size={14} />} onPress={() => setColor(k)} />)}
        </Row>
      </View>
      {!group ? (
        <View style={{ gap: space.sm }}>
          <Txt small bold>{t('Comptes du groupe')}</Txt>
          {shareable.length ? <AccountChecklist accounts={shareable} picked={picked} onChange={setPicked} lockOrg={lock} /> : <Txt small muted>{t('Connectez d’abord des comptes.')}</Txt>}
        </View>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Fiche d'un groupe
// ---------------------------------------------------------------------------

export function GroupSheet({ g, onClose, onChanged }: { g: ManagedGroup; onClose: () => void; onChanged: (text?: string) => void }) {
  const { accounts, spaces, reloadGroups, refresh, config } = useSession()
  const [shares, setShares] = useState<Share[] | null>(null)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [editing, setEditing] = useState(false)
  const [adding, setAdding] = useState<string[] | null>(null)
  const [connecting, setConnecting] = useState<Platform | null>(null)
  const [email, setEmail] = useState('')
  const [kw, setKw] = useState(false)
  const [role, setRole] = useState<CmRole>('editor')
  const [linkRole, setLinkRole] = useState<CmRole>('viewer')
  const load = () => { if (g.can_share) getShares(g.id).then(setShares).catch(e => setErr((e as Error).message)) }
  useEffect(load, [g.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const byKey = new Map(accounts.map(a => [accKey(a), a]))
  const members = g.accounts.map(x => byKey.get(accKey(x))).filter(Boolean) as Account[]
  const addable = addableToGroup(accounts, spaces, g)
  const run = async (fn: () => Promise<unknown>, done?: string) => {
    setErr(''); setOk('')
    try { await fn(); if (done) setOk(done) } catch (e) { setErr((e as Error).message) }
  }
  const saveAccounts = (keys: string[], done: string) => run(async () => { await updateGroup(g.org_id, g.id, { accounts: keys.map(fromKey) }); await reloadGroups(); onChanged() }, done)
  if (editing) return <GroupEditor group={g} onClose={() => setEditing(false)} onSaved={async () => { setEditing(false); await reloadGroups(); onChanged() }} />
  return (
    <Sheet visible title={g.name} onClose={onClose}>
      {g.can_rename ? (
        <Row wrap>
          <Button small icon="edit" title={t('Renommer')} onPress={() => setEditing(true)} />
          <Button small kind="danger" icon="trash" title={t('Supprimer le groupe')} onPress={() => confirm(t('Supprimer le groupe « {group} » ?', { group: g.name }),
            t('Les comptes restent connectés ; les personnes invitées sur ce groupe perdent leur accès.'), t('Supprimer'),
            () => run(async () => { await deleteGroup(g.org_id, g.id); await reloadGroups(); onChanged(t('Groupe « {group} » supprimé.', { group: g.name })); onClose() }))} />
        </Row>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {ok ? <Msg kind="ok">{ok}</Msg> : null}

      <View>
        <Label>{t('Comptes')} · {members.length}</Label>
        {!members.length ? <Txt small muted>{t('Aucun compte dans ce groupe pour l’instant.')}</Txt> : null}
        {members.map(a => (
          <ShareRow key={accKey(a)} lead={<Avatar src={a.avatar_url} name={a.name || a.username} platform={a.platform} size={32} />} title={a.name || a.username || PLATFORM_LABEL[a.platform]}
            sub={PLATFORM_LABEL[a.platform]} removeLabel={t('Retirer {account}', { account: a.name || PLATFORM_LABEL[a.platform] })}
            onRemove={g.can_share ? () => confirm(t('Retirer {account} du groupe « {group} » ?', { account: a.name || PLATFORM_LABEL[a.platform], group: g.name }),
              t('Le compte reste connecté ; les personnes du groupe n’y ont plus accès.'), t('Retirer'),
              () => saveAccounts(g.accounts.map(accKey).filter(k => k !== accKey(a)), t('Compte retiré du groupe.'))) : undefined} />
        ))}
        {adding ? (
          <View style={{ gap: space.sm, marginTop: space.sm }}>
            <AccountChecklist accounts={addable} picked={adding} onChange={setAdding} />
            <Row gap={space.sm}>
              <Button small title={t('Annuler')} flex onPress={() => setAdding(null)} />
              <Button small kind="primary" flex title={t('Ajouter ({n})', { n: adding.length })} disabled={!adding.length}
                onPress={async () => { await saveAccounts([...g.accounts.map(accKey), ...adding], t('Comptes ajoutés au groupe.')); setAdding(null) }} />
            </Row>
          </View>
        ) : g.can_rename || g.can_share ? (
            // Administrateur du groupe sans en être le créateur : il y connecte un de SES comptes (spec §1.7).
            // Créateur : ajouter un compte existant de l'espace, ou en connecter un directement ici (sans compte à
            // ajouter, le bouton « Ajouter » n'apparaissait pas, sans explication).
            <View style={{ gap: space.sm, marginTop: space.sm }}>
              {g.can_rename && addable.length ? <Button small icon="plus" title={t('Ajouter des comptes')} style={{ alignSelf: 'flex-start' }} onPress={() => setAdding([])} /> : null}
              <Txt small muted>{!g.can_rename ? t('Connectez un de vos comptes directement dans ce groupe :')
                : addable.length ? t('Ou connectez un nouveau compte directement dans ce groupe :')
                : t('Aucun autre compte dans cet espace : connectez-en un directement dans ce groupe, il y entre tout de suite.')}</Txt>
              <Row wrap>
                {offeredPlatforms(config).map(p => (
                  <Button key={p} small icon="plus" title={PLATFORM_LABEL[p]} disabled={connecting != null}
                    onPress={() => { setConnecting(p); run(async () => {
                      await openAuthorize((await startOAuthInGroup(p, g.org_id ?? null, g.id)).authorize_url)
                      await reloadGroups(); onChanged()
                    }).finally(() => setConnecting(null)) }} />
                ))}
              </Row>
            </View>
          ) : null}
      </View>

      {g.can_share ? (
        <View style={{ gap: space.sm }}>
          <Label>{t('Personnes')} · {(shares || []).filter(s => s.status !== 'declined').length}</Label>
          {!shares ? <Skeleton h={48} /> : null}
          {shares && !shares.length ? <Txt small muted>{t('Personne d’autre n’a accès à ce groupe.')}</Txt> : null}
          {(shares || []).map(s => (
            <ShareRow key={s.id} lead={<Avatar src={null} name={s.name || s.email} size={32} />} title={s.name || s.email} sub={t(STATUS_NAME[s.status])} removeLabel={t('Retirer {email}', { email: s.email })}
              onRemove={() => confirm(t('Retirer l’accès de {email} au groupe « {group} » ?', { email: s.email, group: g.name }), '', t('Retirer'),
                () => run(async () => { await removeShare(g.id, s.id); load(); onChanged() }, t('Accès retiré.')))}>
              <RoleSelect label="" value={s.role} disabled={s.status === 'declined'}
                onChange={r => run(async () => { await putShare(g.id, s.email, r); load(); onChanged() }, t('Niveau de {email} : {role}.', { email: s.email, role: t(ROLE_NAME[r]) }))} />
              <KeywordsCheck compact role={s.role} value={!!s.keywords} disabled={s.status === 'declined'}
                onChange={v => run(async () => { await putShare(g.id, s.email, s.role, v); load(); onChanged() },
                  v ? t('{email} peut modifier les mots-clés.', { email: s.email }) : t('{email} ne peut plus modifier les mots-clés.', { email: s.email }))} />
              {s.status === 'pending' ? <Button small kind="ghost" title={t('Renvoyer')} style={{ alignSelf: 'flex-start' }} onPress={() => run(() => resendShare(g.id, s.id), t('Invitation renvoyée à {email}.', { email: s.email }))} /> : null}
            </ShareRow>
          ))}
          <Field label={t('Inviter quelqu’un')} value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} placeholder={t('prenom@exemple.fr')} />
          <RoleSelect label={t('Niveau')} value={role} onChange={setRole} />
          <KeywordsCheck role={role} value={kw} onChange={setKw} />
          <Button kind="primary" title={t('Inviter')} disabled={!isEmail(email)} onPress={() => run(async () => {
            const to = email.trim().toLowerCase()
            const s = await putShare(g.id, to, role, role === 'editor' ? kw : undefined)
            setEmail(''); load(); await refresh(); onChanged()
            setOk(s.status === 'accepted' ? t('Niveau de {email} mis à jour.', { email: to }) : t('Invitation envoyée à {email}.', { email: to }))
          })} />
          <RightsNote />
          <Fold title={t('Inviter par un lien')}>
            <Txt small muted>{t('À envoyer par message. Valable 7 jours : toute personne qui a le lien peut rejoindre ce groupe avec le niveau choisi.')}</Txt>
            <RoleSelect label={t('Niveau donné par le lien')} value={linkRole} onChange={setLinkRole} />
            <Button icon="link" title={t('Créer et envoyer un lien')} onPress={() => run(async () => {
              const l = await createInviteLink(g.org_id, g.id, linkRole)
              await RNShare.share({ message: t('Rejoignez « {groupe} » sur Chapote CM ({role}) : {url}', { groupe: l.group_name, role: t(l.role_label), url: l.url }) })
            })} />
            <Button small kind="ghost" title={t('Désactiver les liens de ce groupe')} style={{ alignSelf: 'flex-start' }}
              onPress={() => run(() => revokeInviteLinks(g.org_id, g.id), t('Les liens d’invitation de ce groupe ne marchent plus.'))} />
          </Fold>
        </View>
      ) : null}
    </Sheet>
  )
}

// ---------------------------------------------------------------------------
// Fiche d'une personne
// ---------------------------------------------------------------------------

export function PersonSheet({ p, onClose, onChanged }: { p: SharePerson; onClose: () => void; onChanged: (text?: string) => void }) {
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const run = async (fn: () => Promise<unknown>, done?: string, close = false) => {
    setErr(''); setOk('')
    try { await fn(); if (close) { onChanged(done); onClose() } else { onChanged(); if (done) setOk(done) } } catch (e) { setErr((e as Error).message) }
  }
  const legacyEditable = p.can_manage && p.groups.length === 0
  return (
    <Sheet visible title={p.name || p.email} onClose={onClose}>
      <Txt small muted>{p.name ? `${p.email} · ` : ''}{t(STATUS_NAME[p.status])}{!p.has_account ? ` · ${t('pas encore de compte Chapote')}` : ''}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {ok ? <Msg kind="ok">{ok}</Msg> : null}
      {p.groups.length ? (
        <View>
          <Label>{t('Groupes')}</Label>
          {p.groups.map(g => (
            <ShareRow key={g.share_id} lead={<GroupDot color={g.group_color} />} title={g.group_name} sub={`${nComptes(g.accounts)} · ${t(STATUS_NAME[g.status])}`}
              removeLabel={t('Retirer de {group}', { group: g.group_name })}
              onRemove={p.can_manage ? () => confirm(t('Retirer l’accès de {email} au groupe « {group} » ?', { email: p.email, group: g.group_name }), '', t('Retirer'),
                () => run(() => removeShare(g.group_id, g.share_id), t('Accès retiré.'), p.groups.length === 1 && !p.other_access.length)) : undefined}>
              <RoleSelect label="" value={g.role} disabled={!p.can_manage || g.status === 'declined'}
                onChange={r => run(() => setPersonRole(p.email, r, [g.group_id]), t('Niveau sur « {group} » : {role}.', { group: g.group_name, role: t(ROLE_NAME[r]) }))} />
              <KeywordsCheck compact role={g.role} value={!!g.keywords} disabled={!p.can_manage || g.status === 'declined'}
                onChange={v => run(() => setPersonRole(p.email, g.role, [g.group_id], v),
                  v ? t('Peut modifier les mots-clés de « {group} ».', { group: g.group_name }) : t('Ne peut plus modifier les mots-clés de « {group} ».', { group: g.group_name }))} />
            </ShareRow>
          ))}
        </View>
      ) : null}
      {p.other_access.length ? (
        <View>
          <Label>{t('Autres accès')}</Label>
          {p.other_access.map(o => (
            <ShareRow key={o.org_id} lead={<View />} title={o.owner ? t('Propriétaire des comptes') : o.all ? t('Tous les comptes') : nComptes(o.accounts)}
              sub={`${o.pending ? t('En attente') : t('A accepté')}${!o.all && !o.owner ? ` · ${t('partage d’avant les groupes')}` : ''}`}>
              {legacyEditable && !o.owner && !o.team_admin
                ? <RoleSelect label="" value={o.role} noAdmin={o.all} onChange={r => run(() => setPersonRole(p.email, r), t('Niveau mis à jour.'))} />
                : <Txt small muted>{t(o.role_label)}</Txt>}
            </ShareRow>
          ))}
        </View>
      ) : null}
      <RightsNote />
      {p.can_manage ? (
        <View style={{ gap: space.sm }}>
          {hasPending(p) ? <Button title={t('Renvoyer l’invitation')} onPress={() => run(() => resendPerson(p.email), t('Invitation renvoyée à {email}.', { email: p.email }))} /> : null}
          <Button kind="danger" title={t('Retirer l’accès partout')} onPress={() => confirm(t('Retirer tous les accès de {email} ?', { email: p.email }),
            t('Vos comptes, le planning et la bibliothèque restent.'), t('Retirer'),
            () => run(() => removeEverywhere(p.email), t('Accès de {email} retirés.', { email: p.email }), true))} />
        </View>
      ) : null}
    </Sheet>
  )
}
