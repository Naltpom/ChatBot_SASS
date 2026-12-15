// Invitations reçues (groupes partagés avec moi, en attente) : Partage et la 2e étape de /bienvenue. Accepter ouvre
// l'accès tout de suite ; adresse pas encore confirmée : le serveur refuse, on propose de renvoyer l'e-mail de
// confirmation à la place du bouton « Accepter » (refuser reste possible).
import { useEffect, useRef, useState } from 'react'
import { requestEmailVerification, type Invitation } from '../../../lib/api'
import { acceptInvitation, declineInvitation } from './api'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { Msg } from '../../../ui/ui'
import { GroupAvatarOf } from '../../../ui/GroupAvatar'

const n_comptes = (n: number) => (n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n }))

export function Invitations({ list, highlight = null, onAnswered, title }: {
  list: Invitation[]; highlight?: number | null; onAnswered: (text: string) => void; title?: string
}) {
  const { refresh, reloadGroups } = useSession()
  const [busy, setBusy] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const [sent, setSent] = useState(false)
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
  const confirm = async () => {
    setErr('')
    try { await requestEmailVerification(); setSent(true) } catch (e) { setErr((e as Error).message) }
  }
  const unverified = list.some(i => i.needs_verification)
  return (
    <section className="card col" aria-labelledby="t-inv" style={{ gap: 6, borderColor: 'var(--primary)' }}>
      <h2 id="t-inv">{title ?? t('Invitations reçues')}</h2>
      {unverified && <Msg kind={sent ? 'ok' : 'info'}>{sent
        ? t('E-mail de confirmation envoyé : ouvrez le lien qu’il contient, puis revenez accepter.')
        : t('Pour accepter, confirmez d’abord votre adresse e-mail : cela prouve que l’invitation vous est bien destinée.')}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <ul className="list">
        {list.map(i => (
          <li key={i.id} ref={i.id === highlight ? ref : undefined} style={{ flexWrap: 'wrap', ...(i.id === highlight ? { background: 'var(--surface-2)', margin: '0 -12px', padding: '12px' } : {}) }}>
            <GroupAvatarOf id={i.group_id} name={i.group_name} color={i.group_color} avatar_url={i.group_avatar_url} size={28} known />
            <div className="grow" style={{ flex: '1 1 200px', minWidth: 0 }}>
              <div className="strong ellipsis">{i.group_name}</div>
              <div className="tiny muted">
                {[(i.invited_by || i.owner) && t('De {owner}', { owner: i.invited_by || i.owner }), n_comptes(i.accounts), t(i.role_label)].filter(Boolean).join(' · ')}
              </div>
              {i.group_description && <div className="tiny muted ellipsis">{i.group_description}</div>}
            </div>
            <div className="row-nw" style={{ gap: 8, marginLeft: 'auto' }}>
              <button type="button" className="btn btn-sm" disabled={busy === i.id} onClick={() => answer(i, false)}>{t('Refuser')}</button>
              {i.needs_verification
                ? <button type="button" className="btn btn-sm btn-primary" disabled={sent} onClick={confirm}>{t('Confirmer mon adresse')}</button>
                : <button type="button" className="btn btn-sm btn-primary" disabled={busy === i.id} onClick={() => answer(i, true)}>{t('Accepter')}</button>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
