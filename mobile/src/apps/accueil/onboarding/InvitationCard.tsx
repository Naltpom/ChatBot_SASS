import { acceptInvitation, declineInvitation, type Invitation } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { errorInfo } from '../../../lib/session-logic'
import { showDialog } from '../../../ui/dialog'
import { GroupAvatarOf } from '../../../ui/GroupAvatar'
import { Button, Card, Row, Txt } from '../../../ui/kit'

/** Invitation reçue, acceptée ou refusée sur place : utilisée par l'inscription (welcome). Ailleurs, les invitations
 *  se traitent dans Partage ; la feuille « Afficher » n'y renvoie que par un lien. */
export function InvitationCard({ inv }: { inv: Invitation }) {
  const { refresh, reloadGroups } = useSession()
  const n = Array.isArray(inv.accounts) ? inv.accounts.length : inv.accounts
  const done = async () => { await refresh(); await reloadGroups() }
  return (
    <Card>
      <Row gap={8}><GroupAvatarOf id={inv.group_id} name={inv.group_name} color={inv.group_color} avatar_url={inv.group_avatar_url} size={28} known /><Txt bold style={{ flex: 1 }}>{inv.group_name}</Txt></Row>
      <Txt small muted>{t('{who} vous invite : {role}', { who: inv.invited_by || inv.owner || t('Quelqu’un'), role: inv.role_label ? t(inv.role_label) : '' })}{n ? ` · ${n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n })}` : ''}{inv.owner ? ` · ${t('chez {owner}', { owner: inv.owner })}` : ''}</Txt>
      <Row>
        <Button flex small kind="primary" title={t('Accepter')} onPress={async () => { try { await acceptInvitation(inv.id); await done() } catch (e) { showDialog(t('Erreur'), errorInfo(e).message || '') } }} />
        <Button flex small kind="danger" title={t('Refuser')} onPress={async () => { try { await declineInvitation(inv.id); await done() } catch (e) { showDialog(t('Erreur'), errorInfo(e).message || '') } }} />
      </Row>
    </Card>
  )
}
