// « J'ai un lien d'invitation » : coller un lien reçu par message quand il n'ouvre pas l'app tout seul. Même carte
// à l'étape « Vos comptes » de l'inscription et dans Partage (la page du lien, /api/cm/join, renvoie vers les deux).
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { inviteToken } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { Button, Card, Field, Txt } from '../../../ui/kit'

export function JoinByLink({ email, hint }: { email?: string | null; hint?: string }) {
  const router = useRouter()
  const [link, setLink] = useState('')
  const tok = inviteToken(link)
  return (
    <Card>
      <Txt bold>{t('J’ai un lien d’invitation')}</Txt>
      <Txt small muted>{hint ?? t('Collez le lien d’invitation reçu par message, ou demandez qu’on vous invite avec {email}.', { email: email || '' })}</Txt>
      <Field label={t('Lien d’invitation')} value={link} onChangeText={setLink} placeholder="https://cm.chapote.fr/api/cm/join?t=…" autoCapitalize="none" autoCorrect={false} />
      <Button title={t('Ouvrir l’invitation')} disabled={!tok} onPress={() => { if (tok) router.push({ pathname: '/join', params: { t: tok } }) }} />
    </Card>
  )
}
