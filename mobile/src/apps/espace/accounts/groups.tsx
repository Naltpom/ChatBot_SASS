// Mes réseaux › Groupes (comme cm/src/apps/espace/accounts/GroupsPage.tsx, /comptes/groupes du site) : mes groupes
// (ceux que j'ai créés ou dont je suis admin), à côté de la liste des comptes. Mêmes fiche et éditeur que dans Partage,
// qui garde aussi ses groupes. `group` : groupe à ouvrir (?group= de l'écran Comptes).
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { getSharingPeople, type ManagedGroup } from '../../../lib/api-sharing'
import { useLoad, useSession } from '../../../lib/session'
import { useChanged, useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { Msg, Skeleton, Txt } from '../../../ui/kit'
import { useTheme } from '../../../ui/theme'
import { GroupEditor, GroupSheet, GroupsView, shareableAccounts } from '../sharing'

type Note = { kind: 'ok' | 'info' | 'err'; text: string } | null

export function AccountGroups({ group }: { group: number | null }) {
  const router = useRouter()
  const { c } = useTheme()
  const { groups, accounts, reloadGroups } = useSession()
  const people = useLoad(() => getSharingPeople().catch(() => []), [], 'accounts.groups.people')
  const [note, setNote] = useState<Note>(null)
  const [creating, setCreating] = useState(false)
  const [groupId, setGroupId] = useState<number | null>(group)
  const [read, setRead] = useState(false)
  useEffect(() => { reloadGroups().catch(() => {}).finally(() => setRead(true)) }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois au montage : la session relit déjà les groupes quand reloadGroups change
  if (useChanged(group) && group != null) setGroupId(group)

  const mine = (groups as ManagedGroup[]).filter(g => g.can_share)
  const shared = groups.length - mine.length
  const open = groupId != null ? mine.find(g => g.id === groupId) ?? null : null
  const check = useChangedOrMount(groupId, open, read)
  if (check && groupId != null && !open && read) { setNote({ kind: 'info', text: t('Ce groupe n’existe plus, ou vous ne le gérez pas.') }); setGroupId(null) }
  const done = (text?: string) => { people.reload(); if (text) setNote({ kind: 'ok', text }) }

  return (
    <>
      {note ? <Msg kind={note.kind}>{note.text}</Msg> : null}
      {!read && !groups.length ? <Skeleton h={64} n={3} /> : (
        <GroupsView groups={mine} people={people.data || []} canCreate={shareableAccounts(accounts).length > 0} onOpen={g => setGroupId(g.id)} onCreate={() => setCreating(true)} />
      )}
      <Txt small muted>
        {shared > 0 ? t('Groupes partagés avec vous et personnes invitées :') : t('Pour inviter quelqu’un sur un groupe :')} <Txt small bold color={c.primary} onPress={() => router.push('/people')}>{t('Partage')}</Txt>
      </Txt>
      {creating ? <GroupEditor group={null} onClose={() => setCreating(false)} onSaved={async g => {
        setCreating(false); await reloadGroups(); setNote({ kind: 'ok', text: t('Groupe « {group} » créé.', { group: g.name }) }); setGroupId(g.id)
      }} /> : null}
      {open ? <GroupSheet key={open.id} g={open} onClose={() => setGroupId(null)} onChanged={done} /> : null}
    </>
  )
}
