// Rejoindre un groupe avec un lien d'invitation (chapotecm://join?t=…, ou lien collé dans l'app) ; même parcours
// que /partage?lien=… sur le site. Pas connecté : le lien est gardé, et l'écran revient après la connexion.
// Après « Rejoindre » : l'écran Partage, vue « Partagé avec moi ».
import AsyncStorage from '@react-native-async-storage/async-storage'
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { acceptInviteLink, previewInviteLink, type LinkPreview } from '../../../lib/api-sharing'
import { useSession } from '../../../lib/session'
import { useChangedOrMount } from '../../../lib/hooks'
import { StickyFooter } from '../../../ui/steps'
import { Button, Card, H1, Msg, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { t } from '../../../lib/i18n'
import { errorInfo } from '../../../lib/session-logic'
import { GroupAvatarOf } from '../../../ui/GroupAvatar'

export const PENDING_JOIN = 'cm.pending-join'

export default function Join() {
  const { t: token } = useLocalSearchParams<{ t?: string }>()
  const router = useRouter()
  const { me, refresh, reloadGroups } = useSession()
  const [info, setInfo] = useState<LinkPreview | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const linkChanged = useChangedOrMount(token, me)
  if (linkChanged && !token) setErr(t('Lien incomplet.'))
  useEffect(() => {
    if (!token) return
    if (!me) { AsyncStorage.setItem(PENDING_JOIN, token).catch(() => {}); return }
    AsyncStorage.removeItem(PENDING_JOIN).catch(() => {})
    previewInviteLink(token).then(setInfo).catch((e: Error) => setErr(e?.message || t('Lien invalide')))
  }, [token, me])
  const join = async () => {
    if (!token) return
    setErr(null)
    try {
      await acceptInviteLink(token)
      await refresh(); await reloadGroups()
      router.replace({ pathname: '/people', params: { view: 'avec-moi' } })
    } catch (e) { setErr(errorInfo(e).message || t('Impossible de rejoindre')) }
  }
  return (
    <Screen footer={info && !info.already_member ? (
      <StickyFooter>
        <Button kind="primary" title={t('Rejoindre « {groupe} »', { groupe: info.group_name })} onPress={join} style={{ minHeight: 52 }} />
        <Button kind="ghost" title={t('Plus tard')} onPress={() => router.replace('/')} />
      </StickyFooter>
    ) : undefined}>
      <Stack.Screen options={{ title: t('Invitation') }} />
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!me ? (
        <View style={{ gap: space.md, paddingTop: space.md }}>
          <H1>{t('Une invitation vous attend')}</H1>
          <Txt muted>{t('Connectez-vous ou créez votre compte : vous reviendrez ici pour rejoindre le groupe.')}</Txt>
          <Button kind="primary" title={t('Se connecter ou créer un compte')} onPress={() => router.replace('/login')} />
        </View>
      ) : !info && !err ? <Skeleton h={160} /> : null}
      {info ? (
        <View style={{ gap: space.md, paddingTop: space.md }}>
          <H1>{t('On vous invite à rejoindre « {groupe} »', { groupe: info.group_name })}</H1>
          <Card>
            <Row gap={space.sm}><GroupAvatarOf id={info.group_id} name={info.group_name} color={info.group_color} avatar_url={info.group_avatar_url} size={40} known /><Txt bold>{info.group_name}</Txt></Row>
            <Txt small muted>{info.accounts > 1 ? t('{n} comptes', { n: info.accounts }) : t('{n} compte', { n: info.accounts })}{info.owner ? t(' de {nom}', { nom: info.owner }) : ''}{info.invited_by ? t(' · invité par {nom}', { nom: info.invited_by }) : ''}</Txt>
            <Txt small>{t('Votre accès : ')}<Txt small bold>{t(info.role_label)}</Txt></Txt>
          </Card>
          {info.already_member ? (
            <>
              <Msg kind="info">{t('Vous avez déjà accès à ce groupe.')}</Msg>
              <Button kind="primary" title={t('Voir dans Partage')} onPress={() => router.replace({ pathname: '/people', params: { view: 'avec-moi' } })} />
            </>
          ) : null}
        </View>
      ) : null}
    </Screen>
  )
}
