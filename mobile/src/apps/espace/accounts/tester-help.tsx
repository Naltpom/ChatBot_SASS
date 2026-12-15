// Connexion Instagram ou Threads refusée pendant la phase de test de l'app Meta : étapes pour accepter l'invitation
// de testeur, page d'invitation ouverte par Linking (l'app Instagram ou Threads la prend si elle est installée, sinon
// le navigateur), nouvel essai, et pseudo à envoyer aux admins quand Chapote ne le connaît pas
// (règles : core/apps/espace/accounts/meta-testers.ts).
import { useState } from 'react'
import { Linking, View } from 'react-native'
import { PLATFORM_LABEL, reportTesterFailure } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { cleanTesterUsername, TESTER_INVITE_URL, TESTER_USERNAME_MAX, type TesterPlatform } from '../../../core/apps/espace/accounts/meta-testers.ts'
import { Button, Card, Field, H2, Msg, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'

const STEPS: Record<TesterPlatform, () => string[]> = {
  instagram: () => [
    t('1. Ouvrez la page « Applications et sites web » d’Instagram, connecté au compte à relier.'),
    t('2. Onglet « Invitations de testeur » : touchez « Accepter » en face de Chapote Publisher.'),
    t('3. Revenez ici et touchez « J’ai accepté, réessayer ». L’invitation peut mettre quelques minutes à apparaître.'),
  ],
  threads: () => [
    t('1. Ouvrez les paramètres du compte Threads, connecté au profil à relier.'),
    t('2. « Autorisations du site web » puis « Invitations » : acceptez celle de Chapote Publisher.'),
    t('3. Revenez ici et touchez « J’ai accepté, réessayer ». L’invitation peut mettre quelques minutes à apparaître.'),
  ],
}

function UsernameForm({ platform }: { platform: TesterPlatform }) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const send = async () => {
    const name = cleanTesterUsername(value)
    if (!name) { setErr(t('Pseudo invalide : lettres, chiffres, points et tirets bas, 30 caractères au plus.')); return }
    setBusy(true); setErr(null)
    try {
      await reportTesterFailure(platform, { username: name })
      setDone(t('Pseudo envoyé : l’équipe de Chapote vous invite comme testeur, puis vous pourrez accepter l’invitation.'))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  if (done) return <Msg kind="ok">{done}</Msg>
  return (
    <View style={{ gap: space.sm }}>
      <Field label={platform === 'instagram' ? t('Votre pseudo Instagram (facultatif)') : t('Votre pseudo Threads (facultatif)')}
        value={value} onChangeText={setValue} maxLength={TESTER_USERNAME_MAX + 1} autoCapitalize="none" autoCorrect={false}
        autoComplete="username" placeholder="@pseudo" error={err}
        hint={t('Envoyé à l’équipe de Chapote pour qu’elle invite ce compte comme testeur.')} />
      <Button title={t('Envoyer mon pseudo')} onPress={send} loading={busy} disabled={busy || !value.trim()} />
    </View>
  )
}

export function TesterHelp({ platform, askUsername, onRetry }: { platform: TesterPlatform; askUsername: boolean; onRetry: () => void }) {
  return (
    <Card style={{ gap: space.sm }}>
      <H2>{t('Accepter l’invitation de testeur')}</H2>
      <Txt muted>{t('{plateforme} est en phase de test chez Meta : seuls les comptes invités comme testeurs, invitation acceptée, peuvent se connecter.', { plateforme: PLATFORM_LABEL[platform] })}</Txt>
      {STEPS[platform]().map(step => <Txt key={step}>{step}</Txt>)}
      <Button kind="primary" icon="link" title={t('Ouvrir la page d’invitation')}
        onPress={() => { Linking.openURL(TESTER_INVITE_URL[platform]).catch(() => {}) }} />
      <Button title={t('J’ai accepté, réessayer')} onPress={onRetry} />
      {askUsername ? <UsernameForm platform={platform} /> : null}
    </Card>
  )
}
