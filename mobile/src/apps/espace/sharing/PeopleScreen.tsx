// Partage (comme cm/src/apps/espace/sharing/PeoplePage.tsx, route /partage du site) : qui peut voir ou publier sur mes comptes.
// Action principale : « Donner accès ». En haut, seulement s'il y en a : les invitations reçues (?invitation= la met
// en avant). Puis Personnes · Mes groupes · Partagé avec moi, chaque vue seulement si elle a du contenu.
// Paramètres : ?group=<id> ouvre un groupe, ?person=<e-mail> une personne, ?view=personnes|groupes|avec-moi.
// Les groupes se créent et se gèrent ici (plus dans Comptes) : photo, titre, description, membres. Partager = ajouter
// quelqu'un à un groupe (fusion du 01/12/2026) : plus d'accès « tous les comptes » ni de compte seul.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useEffect, useMemo, useState } from 'react'
import { View } from 'react-native'
import { acceptInvitation, declineInvitation, requestEmailVerification, type Invitation } from '../../../lib/api'
import {
  getDisplayName, getSharedWithMe, getSharingPeople, leaveShare, saveDisplayName, type ManagedGroup, type SharePerson, type SharedWithMe,
} from '../../../lib/api-sharing'
import { useLoad, useSession } from '../../../lib/session'
import { useChanged, useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { GiveAccessSheet, GroupEditor, GroupSheet, nComptes, PersonSheet } from './components'
import { JoinByLink } from './JoinByLink'
import { filterPeople, hasPending, listTools, peopleByGroup, ROLE_NAME, shareableAccounts, STATUS_NAME, views, type View as Vue } from './logic'
import { showDialog } from '../../../ui/dialog'
import { Avatar, Button, Card, Chip, Empty, Field, Icon, Label, Msg, Row, Screen, SearchField, Seg, Skeleton, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { GroupAvatar, GroupAvatarOf } from '../../../ui/GroupAvatar'
import { canLeaveAll, sharedGroupDescription } from '../../../core/socle/groups.ts'

const VIEW_LABEL: Record<Vue, string> = { personnes: 'Personnes', groupes: 'Mes groupes', 'avec-moi': 'Partagé avec moi' }
type Note = { kind: 'ok' | 'err' | 'info'; text: string } | null

function Invitations({ list, highlight, onStart, onAnswered }: { list: Invitation[]; highlight: number | null; onStart: () => void; onAnswered: (text: string) => void }) {
  const { c } = useTheme()
  const { refresh, reloadGroups } = useSession()
  const [err, setErr] = useState('')
  const [sent, setSent] = useState(false)
  const answer = async (i: Invitation, yes: boolean) => {
    setErr(''); onStart()
    try {
      if (yes) await acceptInvitation(i.id); else await declineInvitation(i.id)
      await refresh(); await reloadGroups()
      onAnswered(yes ? t('Vous avez maintenant accès à « {group} ».', { group: i.group_name }) : t('Invitation refusée.'))
    } catch (e) { setErr((e as Error).message) }
  }
  // Adresse pas encore confirmée : le serveur refuse d'accepter ; on renvoie l'e-mail de confirmation.
  const confirm = async () => {
    setErr('')
    try { await requestEmailVerification(); setSent(true) } catch (e) { setErr((e as Error).message) }
  }
  return (
    <Card style={{ borderColor: c.primary, borderWidth: 1 }}>
      <Label>{t('Invitations reçues')}</Label>
      {list.some(i => i.needs_verification) ? <Msg kind={sent ? 'ok' : 'info'}>{sent
        ? t('E-mail de confirmation envoyé : ouvrez le lien qu’il contient, puis revenez accepter.')
        : t('Pour accepter, confirmez d’abord votre adresse e-mail : cela prouve que l’invitation vous est bien destinée.')}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {list.map(i => {
        const n = Array.isArray(i.accounts) ? i.accounts.length : i.accounts
        return (
          <View key={i.id} style={{ gap: space.sm, paddingVertical: space.sm, borderRadius: 12, ...(i.id === highlight ? { backgroundColor: c.surface2, paddingHorizontal: space.sm } : {}) }}>
            <Row gap={space.sm}><GroupAvatarOf id={i.group_id} name={i.group_name} color={i.group_color} avatar_url={i.group_avatar_url} size={28} known /><Txt bold style={{ flex: 1 }} numberOfLines={1}>{i.group_name}</Txt></Row>
            <Txt small muted>{[(i.invited_by || i.owner) && t('De {owner}', { owner: i.invited_by || i.owner }), nComptes(n), t(i.role_label)].filter(Boolean).join(' · ')}</Txt>
            <Row gap={space.sm}>
              <Button small flex title={t('Refuser')} onPress={() => answer(i, false)} />
              {i.needs_verification
                ? <Button small flex kind="primary" title={t('Confirmer mon adresse')} disabled={sent} onPress={confirm} />
                : <Button small flex kind="primary" title={t('Accepter')} onPress={() => answer(i, true)} />}
            </Row>
          </View>
        )
      })}
    </Card>
  )
}

function PeopleView({ people, onOpen }: { people: SharePerson[]; onOpen: (p: SharePerson) => void }) {
  const { c } = useTheme()
  const tools = listTools(people.length)
  const [pending, setPending] = useState(false)
  const [q, setQ] = useState('')
  const shown = filterPeople(people, { pending, q })
  const waiting = people.filter(hasPending).length
  return (
    <View style={{ gap: space.sm }}>
      {tools.search ? <SearchField value={q} onChangeText={setQ} placeholder={t('Rechercher une personne (nom, e-mail)')} /> : null}
      {tools.chips && waiting > 0 ? (
        <Row wrap>
          <Chip label={`${t('Toutes')} · ${people.length}`} selected={!pending} onPress={() => setPending(false)} />
          <Chip label={`${t('En attente')} · ${waiting}`} selected={pending} onPress={() => setPending(true)} />
        </Row>
      ) : null}
      {!shown.length ? <Txt small muted>{t('Personne ne correspond.')}</Txt> : null}
      {shown.map(p => (
        <Card key={p.email} onPress={() => onOpen(p)} accessibilityLabel={`${p.name || p.email}, ${t(STATUS_NAME[p.status])}, ${t(ROLE_NAME[p.role])}`}>
          <Row gap={space.md}>
            <Avatar src={null} name={p.name || p.email} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Txt bold numberOfLines={1}>{p.name || p.email}</Txt>
              <Txt small muted numberOfLines={1}>{[t(STATUS_NAME[p.status]), nComptes(p.accounts), t(ROLE_NAME[p.role])].join(' · ')}</Txt>
            </View>
            {p.status === 'pending' ? <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: c.primary }} /> : null}
            <Icon name="right" size={16} color={c.faint} />
          </Row>
        </Card>
      ))}
    </View>
  )
}

function GroupsView({ groups, people, canCreate, onOpen, onCreate }: { groups: ManagedGroup[]; people: SharePerson[]; canCreate: boolean; onOpen: (g: ManagedGroup) => void; onCreate: () => void }) {
  const { c } = useTheme()
  const [q, setQ] = useState('')
  const count = useMemo(() => peopleByGroup(people), [people])
  const shown = groups.filter(g => !q.trim() || g.name.toLowerCase().includes(q.trim().toLowerCase()))
  return (
    <View style={{ gap: space.sm }}>
      <Txt small muted>{t('Un groupe réunit les comptes d’un client ou d’un projet, pour les partager d’un coup.')}</Txt>
      {canCreate ? <Button small icon="plus" title={t('Nouveau groupe')} style={{ alignSelf: 'flex-start' }} onPress={onCreate} /> : null}
      {listTools(groups.length).search ? <SearchField value={q} onChangeText={setQ} placeholder={t('Rechercher un groupe')} /> : null}
      {!groups.length ? <Txt small muted>{t('Aucun groupe pour l’instant.')}</Txt> : groups.length && !shown.length ? <Txt small muted>{t('Aucun groupe ne correspond.')}</Txt> : null}
      {shown.map(g => {
        const n = count.get(g.id) || 0
        return (
          <Card key={g.id} onPress={() => onOpen(g)} accessibilityLabel={g.name}>
            <Row gap={space.md}>
              <GroupAvatar group={g} size={40} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt bold numberOfLines={1}>{g.name}</Txt>
                <Txt small muted>{nComptes(g.accounts.length)} · {n === 0 ? t('pas partagé') : n > 1 ? t('{n} membres', { n }) : t('{n} membre', { n })}</Txt>
                {g.description ? <Txt small muted numberOfLines={1}>{g.description}</Txt> : null}
              </View>
              <Icon name="right" size={16} color={c.faint} />
            </Row>
          </Card>
        )
      })}
    </View>
  )
}

function WithMeView({ list, onChanged }: { list: SharedWithMe[]; onChanged: (text: string) => void }) {
  const { refresh, reloadGroups, groups } = useSession()
  const [err, setErr] = useState('')
  const leave = (question: string, org: number, group?: number) => showDialog(question, undefined, [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Quitter'), style: 'destructive', onPress: async () => {
      setErr('')
      try { await leaveShare(org, group); await refresh(); await reloadGroups(); onChanged(t('C’est fait : vous n’y avez plus accès.')) }
      catch (e) { setErr((e as Error).message) }
    } },
  ])
  return (
    <View style={{ gap: space.sm }}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {list.map(s => {
        const owner = s.owner || t('Quelqu’un')
        return (
          <Card key={s.org_id}>
            <Row gap={space.md}>
              <Avatar src={null} name={owner} />
              <View style={{ flex: 1 }}>
                <Txt bold numberOfLines={1}>{t('Comptes de {name}', { name: owner })}</Txt>
                <Txt small muted>{nComptes(s.accounts)} · {t(s.role_label)}</Txt>
              </View>
            </Row>
            {s.groups.map(g => (
              <Row key={g.share_id} gap={space.sm}>
                <GroupAvatarOf id={g.group_id} name={g.group_name} color={g.group_color} avatar_url={g.group_avatar_url} size={28} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Txt small bold numberOfLines={1}>{g.group_name}</Txt>
                  <Txt small muted>{nComptes(g.accounts)} · {t(g.role_label)}</Txt>
                  {sharedGroupDescription(g, groups) ? <Txt small muted numberOfLines={2}>{sharedGroupDescription(g, groups)}</Txt> : null}
                </View>
                <Button small kind="ghost" title={t('Quitter')} onPress={() => leave(t('Quitter « {group} » ? Vous n’aurez plus accès à ses comptes.', { group: g.group_name }), s.org_id, g.group_id)} />
              </Row>
            ))}
            {canLeaveAll(s)
              ? <Button small kind="danger" title={t('Tout quitter')} style={{ alignSelf: 'flex-start' }} onPress={() => leave(t('Ne plus avoir accès à rien de ce que {owner} partage avec vous ?', { owner }), s.org_id)} />
              : null}
          </Card>
        )
      })}
    </View>
  )
}

function DisplayName() {
  const { refresh } = useSession()
  const [name, setName] = useState<string | null>(null)
  const [saved, setSaved] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { getDisplayName().then(n => { setName(n); setSaved(n) }).catch(() => setName(null)) }, [])
  if (name === null) return null
  const save = async () => {
    setErr('')
    try { const r = await saveDisplayName(name.trim()); setName(r.display_name); setSaved(r.display_name); await refresh() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <Card>
      <Field label={t('Votre nom affiché')} value={name} onChangeText={setName} maxLength={120} placeholder={t('Ex. Studio Nathan')}
        hint={t('Ce que voient les personnes avec qui vous partagez, dans leurs invitations et leur page Partage. C’est aussi le nom de votre compte.')} />
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Button small title={t('Enregistrer')} disabled={!name.trim() || name.trim() === saved} style={{ alignSelf: 'flex-start' }} onPress={save} />
    </Card>
  )
}

export default function People() {
  const router = useRouter()
  const params = useLocalSearchParams<{ group?: string; person?: string; invitation?: string; view?: string }>()
  const { groups, accounts, invitations, reloadGroups, reloadInvitations } = useSession()
  const people = useLoad(() => getSharingPeople(), [], 'partage.people')
  const withMe = useLoad(() => getSharedWithMe(), [], 'partage.withme')
  const [note, setNote] = useState<Note>(null)
  const [giving, setGiving] = useState(false)
  const [creating, setCreating] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [view, setView] = useState<Vue | null>((params.view as Vue) || null)
  const [groupId, setGroupId] = useState<number | null>(params.group ? Number(params.group) || null : null)
  const [person, setPerson] = useState<string | null>(params.person ? String(params.person).toLowerCase() : null)
  const [highlight, setHighlight] = useState<number | null>(params.invitation ? Number(params.invitation) || null : null)
  // `groupsRead` : groupes relus, même vides (?group= d'un groupe disparu : la note au lieu d'attendre).
  const [groupsRead, setGroupsRead] = useState(false)
  useEffect(() => { reloadGroups().catch(() => {}).finally(() => setGroupsRead(true)) }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois au montage : la session relit déjà les groupes quand reloadGroups change (compte, espaces), l'écran ne marque groupsRead qu'à cette première lecture
  // Invitations relues à l'ouverture et à chaque nouveau lien (notification touchée app ouverte : pas de retour au
  // premier plan, donc pas de relecture par la session) ; « n'attend plus » seulement une fois relues.
  const [invRead, setInvRead] = useState(false)
  const invitationChanged = useChanged(params.invitation)
  if (invitationChanged) setInvRead(false)
  useEffect(() => { reloadInvitations().finally(() => setInvRead(true)) }, [params.invitation]) // eslint-disable-line react-hooks/exhaustive-deps -- reloadInvitations vient de la session : relu à l'ouverture et à chaque nouveau lien d'invitation
  // Écran déjà ouvert et nouveau lien (cloche, join) : les paramètres reprennent la main.
  const viewChanged = useChanged(params.view)
  if (viewChanged && params.view) setView(params.view as Vue)
  const groupChanged = useChanged(params.group)
  if (groupChanged && params.group) setGroupId(Number(params.group) || null)
  const personChanged = useChanged(params.person)
  if (personChanged && params.person) setPerson(String(params.person).toLowerCase())
  if (invitationChanged && params.invitation) setHighlight(Number(params.invitation) || null)

  const mine = (groups as ManagedGroup[]).filter(g => g.can_share)
  const shareable = shareableAccounts(accounts)
  const peopleList = people.data || []
  const withMeList = withMe.data || []
  const v = views({ people: peopleList.length, groups: mine.length, withMe: withMeList.length, canCreate: shareable.length > 0 }, view)
  // Tant qu'une des deux listes n'a pas répondu : squelette (sinon l'état vide clignote chez un invité).
  const loading = [people, withMe].some(x => !x.data && !x.error)
  const canGive = shareable.length > 0 || mine.length > 0
  const nothing = !loading && !people.error && !v.tabs.length && !invitations.length
  const openGroup = groupId != null ? mine.find(g => g.id === groupId) || null : null
  const openPerson = person ? peopleList.find(p => p.email === person) || null : null
  const reload = () => { people.reload(); withMe.reload() }
  const done = (text?: string) => { reload(); if (text) setNote({ kind: 'ok', text }) }
  const groupCheck = useChangedOrMount(groupId, openGroup, groups.length, groupsRead, withMe.data)
  if (groupCheck && groupId != null && !openGroup && (groups.length || groupsRead) && withMe.data) {
    if (withMe.data.some(s => s.groups.some(g => g.group_id === groupId))) setView('avec-moi')
    else setNote({ kind: 'info', text: t('Ce groupe n’existe plus, ou vous ne le gérez pas.') })
    setGroupId(null)
  }
  const personCheck = useChangedOrMount(person, openPerson, people.data)
  if (personCheck && person && !openPerson && people.data) {
    setNote({ kind: 'info', text: t('{email} n’a accès à rien de ce que vous gérez.', { email: person }) }); setPerson(null)
  }

  return (
    <Screen refreshing={refreshing} onRefresh={async () => { setRefreshing(true); reload(); await Promise.all([reloadGroups(), reloadInvitations()]); setRefreshing(false) }}>
      {canGive && !nothing ? <Button kind="primary" icon="plus" title={t('Donner accès')} onPress={() => setGiving(true)} /> : null}
      {note ? <Msg kind={note.kind}>{note.text}</Msg> : null}
      {people.error ? <Msg kind="err">{people.error}</Msg> : null}
      {highlight != null && invRead && !invitations.some(i => i.id === highlight) && !loading ? <Msg kind="info">{t('Cette invitation n’attend plus de réponse, ou elle a été envoyée à une autre adresse que la vôtre.')}</Msg> : null}
      {invitations.length ? <Invitations list={invitations} highlight={highlight} onStart={() => setHighlight(null)} onAnswered={text => done(text)} /> : null}
      {loading ? <Skeleton h={64} n={3} /> : null}
      {nothing ? (
        <Empty title={shareable.length ? t('Travaillez à plusieurs') : t('Rien de partagé pour l’instant')} icon="users"
          action={shareable.length
            ? <View style={{ gap: space.sm, alignSelf: 'stretch' }}>
                <Button kind="primary" icon="plus" title={t('Donner accès')} onPress={() => setGiving(true)} />
                <Button icon="plus" title={t('Nouveau groupe')} onPress={() => setCreating(true)} />
              </View>
            : <Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => router.push('/accounts')} />}>
          {shareable.length
            ? t('Donnez accès à vos comptes à un monteur, un client ou un associé : vous choisissez les comptes et ce qu’il peut faire. Ou rangez vos comptes en groupes (un par client) pour filtrer le planning et les statistiques.')
            : t('Connectez un compte pour pouvoir le partager. Si quelqu’un partage ses comptes avec vous, son invitation apparaîtra ici.')}
        </Empty>
      ) : null}
      {v.tabs.length > 1 && v.open ? <Seg<Vue> label={t('Vues du partage')} value={v.open} onChange={setView} options={v.tabs.map(x => [x, t(VIEW_LABEL[x])] as [Vue, string])} /> : null}
      {v.tabs.length === 1 && v.open ? <Label>{t(VIEW_LABEL[v.open])}</Label> : null}
      {v.open === 'personnes' ? <PeopleView people={peopleList} onOpen={p => setPerson(p.email)} /> : null}
      {v.open === 'groupes' ? <GroupsView groups={mine} people={peopleList} canCreate={shareable.length > 0} onOpen={g => setGroupId(g.id)} onCreate={() => setCreating(true)} /> : null}
      {v.open === 'avec-moi' ? <WithMeView list={withMeList} onChanged={text => done(text)} /> : null}
      {!loading ? <JoinByLink hint={t('Un lien reçu par message ne s’ouvre pas dans l’app ? Collez-le ici.')} /> : null}
      {!nothing && !loading ? <DisplayName /> : null}
      {!nothing && !loading ? <Txt small faint>{t('Un compte reste à la personne qui l’a connecté : retirer un accès ne le déconnecte pas, et vos publications restent.')}</Txt> : null}

      {giving ? <GiveAccessSheet onClose={() => setGiving(false)} onDone={text => { setGiving(false); done(text) }} /> : null}
      {creating ? <GroupEditor group={null} onClose={() => setCreating(false)} onSaved={async g => {
        setCreating(false); await reloadGroups(); setNote({ kind: 'ok', text: t('Groupe « {group} » créé.', { group: g.name }) }); setView('groupes'); setGroupId(g.id)
      }} /> : null}
      {openGroup ? <GroupSheet key={openGroup.id} g={openGroup} onClose={() => setGroupId(null)} onChanged={done} /> : null}
      {openPerson ? <PersonSheet key={openPerson.email} p={openPerson} onClose={() => setPerson(null)} onChanged={done} /> : null}
    </Screen>
  )
}
