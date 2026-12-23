// Mes réseaux › Groupes (/comptes/groupes) : mes groupes (ceux que j'ai créés ou dont je suis admin), à côté de la
// liste des comptes. Mêmes fiche et éditeur que dans Partage (../sharing/groups.tsx), qui garde aussi ses groupes.
// ?groupe=<id> ouvre la fiche du groupe.
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { getSharingPeople, GroupEditor, GroupSheet, GroupsView, shareableAccounts, type ManagedGroup } from '../sharing'
import { Msg, Skeleton } from '../../../ui/ui'
import { useLoad, useSession } from '../../../lib/session'
import { useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { NetworksTabs } from './NetworksTabs'

type Note = { kind: 'ok' | 'info' | 'err'; text: string } | null

export default function Groups() {
  const { groups, accounts, reloadGroups } = useSession()
  const [params, setParams] = useSearchParams()
  const people = useLoad(() => getSharingPeople().catch(() => []), [])
  const [note, setNote] = useState<Note>(null)
  const [creating, setCreating] = useState(false)
  const [read, setRead] = useState(false)
  useEffect(() => { reloadGroups().catch(() => {}).finally(() => setRead(true)) }, []) // eslint-disable-line react-hooks/exhaustive-deps -- la session relit déjà les groupes quand reloadGroups change

  const mine = (groups as ManagedGroup[]).filter(g => g.can_share)
  const shared = groups.length - mine.length
  const canCreate = shareableAccounts(accounts).length > 0
  const asked = Number(params.get('groupe')) || null
  const open = asked != null ? mine.find(g => g.id === asked) ?? null : null
  const select = (id: number | null) => setParams(prev => {
    const n = new URLSearchParams(prev)
    if (id != null) n.set('groupe', String(id)); else n.delete('groupe')
    return n
  }, { replace: true })
  // Groupe demandé absent (supprimé, ou partagé avec moi sans que je le gère) : une note, une fois les groupes relus.
  const missing = asked != null && !open && read
  const missingChanged = useChangedOrMount(asked, open, read)
  if (missingChanged && missing) setNote({ kind: 'info', text: t('Ce groupe n’existe plus, ou vous ne le gérez pas.') })
  useEffect(() => { if (missing) select(null) }, [missing]) // eslint-disable-line react-hooks/exhaustive-deps -- select, recréée à chaque rendu, ne fait qu'écrire l'adresse
  const done = (text?: string) => { people.reload(); if (text) setNote({ kind: 'ok', text }) }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Mes réseaux')}</h1>
        </div>
      </div>
      <NetworksTabs />
      {note && <Msg kind={note.kind}>{note.text}</Msg>}
      {!read && !groups.length ? <Skeleton h={64} n={3} /> : (
        <GroupsView groups={mine} people={people.data || []} canCreate={canCreate} onOpen={g => select(g.id)} onCreate={() => setCreating(true)} />
      )}
      <p className="small muted" style={{ margin: 0 }}>
        {shared > 0 ? t('Groupes partagés avec vous et personnes invitées :') : t('Pour inviter quelqu’un sur un groupe :')} <Link to="/partage">{t('Partage')}</Link>
      </p>
      {creating && <GroupEditor group={null} onClose={() => setCreating(false)}
                                onSaved={async g => { setCreating(false); await reloadGroups(); setNote({ kind: 'ok', text: t('Groupe « {group} » créé.', { group: g.name }) }); select(g.id) }} />}
      {open && <GroupSheet key={open.id} g={open} onClose={() => select(null)} onChanged={done} />}
    </>
  )
}
