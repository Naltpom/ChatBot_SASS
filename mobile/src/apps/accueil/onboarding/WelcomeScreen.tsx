// Inscription, étape 2 : connecter ses comptes TikTok, YouTube, Instagram, Threads, Pages Facebook, et/ou accepter une invitation.
// Avec un compte à soi : on continue vers la première vidéo (vers le Drive d'abord pour un tiroir qui en a déjà un).
// Invité seulement : l'inscription se termine ici.
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { openAuthorize, PLATFORM_LABEL, startOAuth, type Platform } from '../../../lib/api'
import { stepTotal } from '../../../lib/onboarding'
import { setExplored } from '../../../lib/explore'
import { useSession } from '../../../lib/session'
import { myDrawer } from '../../../core/socle/spaces.ts'
import { driveVisible } from '../../../core/socle/storage.ts'
import { StepHeader, StickyFooter } from '../../../ui/steps'
import { useOwnAccounts, useSharedAccounts } from '../../../lib/own-accounts'
import { InvitationCard } from '../../../shell/ScopeBar'
import { JoinByLink } from '../../espace/sharing'
import { Missing, StepProgress } from '../../../ui/Progress'
import { Button, Card, H1, Icon, Msg, PlatformLogo, Row, Screen, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { showDialog } from '../../../ui/dialog'
import { offeredPlatforms } from '../../espace/accounts'
import { t } from '../../../lib/i18n'
import { errorInfo } from '../../../lib/session-logic'
import { platformDef } from '../../../lib/platforms'


export default function Welcome() {
  const router = useRouter()
  const { c } = useTheme()
  const { me, signOut, refresh, invitations, config, spaces } = useSession()
  const drive = driveVisible(myDrawer(spaces)?.storage)
  const own = useOwnAccounts()
  const shared = useSharedAccounts()
  const [err, setErr] = useState<string | null>(null)
  const connect = async (p: Platform) => {     // un nouveau compte va toujours dans mon tiroir (null)
    setErr(null)
    try { const { authorize_url } = await startOAuth(p, null); await openAuthorize(authorize_url); await refresh() }
    catch (e) { setErr(errorInfo(e).message || t('Connexion impossible')) }
  }
  const done = (p: Platform) => own.filter(a => a.platform === p)

  return (
    <Screen onRefresh={refresh} footer={
      <StickyFooter>
        {own.length ? (drive
            ? <Button kind="primary" title={t('Continuer : où ranger les vidéos')} onPress={() => router.push('/setup/drive')} style={{ minHeight: 52 }} />
            : <Button kind="primary" title={t('Continuer : ma première vidéo')} onPress={() => router.push('/setup/first-video')} style={{ minHeight: 52 }} />)
          : shared.length ? <Button kind="primary" title={t('Terminer l’inscription')} onPress={() => router.replace('/')} style={{ minHeight: 52 }} />
          : <>
              <Button kind="primary" title={t('Continuer')} disabled style={{ minHeight: 52 }} /><Missing items={[t('un compte connecté ou une invitation acceptée')]} />
              <Button kind="ghost" title={t('Explorer d’abord')} onPress={() => { if (me) setExplored(me.id).then(() => router.replace('/')) }} />
            </>}
      </StickyFooter>
    }>
      <StepHeader n={2} backTo="/onboarding" />
      <View style={{ gap: space.md }}>
        <StepProgress step={2} total={stepTotal(drive)} label={t('Vos comptes')} />
        <H1>{me?.name ? t('{prenom}, connectez vos comptes', { prenom: me.name.split(' ')[0] }) : t('Connectez vos comptes')}</H1>
        <Txt muted>{t('Chapote publie à votre place et relève vos chiffres. La connexion se fait chez TikTok, Google ou Meta (Instagram, Threads, Facebook), puis vous revenez ici.')}</Txt>
      </View>
      {invitations.length ? (
        <View style={{ gap: space.sm }}>
          <Txt bold>{t('Un groupe vous attend')}</Txt>
          {invitations.map(i => <InvitationCard key={i.id} inv={i} />)}
        </View>
      ) : null}
      {shared.length ? <Msg kind="ok">{shared.length > 1 ? t('Invitation acceptée : {n} comptes partagés avec vous.', { n: shared.length }) : t('Invitation acceptée : {n} compte partagé avec vous.', { n: shared.length })}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      <View style={{ gap: space.sm }}>
        {offeredPlatforms(config).map(p => {
          const list = done(p)
          return (
            <Card key={p} onPress={() => connect(p)} accessibilityLabel={list.length ? t('Ajouter un autre compte {plateforme}', { plateforme: PLATFORM_LABEL[p] }) : t('Connecter {plateforme}', { plateforme: PLATFORM_LABEL[p] })}>
              <Row gap={space.md}>
                <PlatformLogo platform={p} size={36} />
                <View style={{ flex: 1 }}>
                  <Txt bold size={17}>{PLATFORM_LABEL[p]}</Txt>
                  <Txt small muted numberOfLines={1}>{list.length ? list.map(a => a.name || a.handle).join(', ') : t(platformDef(p).signupHint)}</Txt>
                </View>
                {list.length
                  ? <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}><Icon name="check" size={18} color={c.ok} /><Txt small bold color={c.ok}>{t('Connecté')}</Txt></View>
                  : <Txt small bold color={c.primary}>{t('Connecter')}</Txt>}
              </Row>
            </Card>
          )
        })}
      </View>
      <Txt small muted>{t('Vous pouvez en connecter plusieurs, et en ajouter d’autres plus tard.')}</Txt>
      <JoinByLink email={me?.email} />
      <Button kind="ghost" small title={t('Pas le bon compte ({email}) ? Changer', { email: me?.email })} onPress={() => showDialog(t('Changer de compte ?'), t('Vous serez déconnecté de ce téléphone.'), [
        { text: t('Annuler'), style: 'cancel' }, { text: t('Se déconnecter'), style: 'destructive', onPress: () => { signOut() } },
      ])} />
    </Screen>
  )
}
