import { t } from '../../lib/i18n'
import { FEATURES } from '../../lib/features'
// Réglages → Notifications. VERSION PROVISOIRE de la refonte : les notifications de ce téléphone, comme avant
// (un interrupteur général, puis un par type), dans la nouvelle rubrique. Le chantier « Notifications » la
// remplace (préférences par personne : Téléphone / Navigateur / E-mail, « Recevoir ici », ?account=).
import { useEffect, useState } from 'react'
import { Switch, View } from 'react-native'
import { disablePush, enablePush, getPush, pushUnsupported, setPushPrefs, type PushPrefs, type PushState } from '../../lib/push'
import { Card, Divider, Msg, Row, Screen, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { useSaved } from '../../features/settings'

const PREF_LABEL: [keyof PushPrefs, string, string][] = [
  ['published', 'Vidéo publiée', 'Quand une vidéo est en ligne.'],
  ['failed', 'Échec de publication', 'Avec la raison, pour réessayer vite.'],
  ['draft', 'Brouillon TikTok à publier', 'La vidéo attend dans l’app TikTok.'],
  ['comments', 'Nouveaux commentaires', 'Regroupés, une fois par minute au plus.'],
  ['messages', 'Messages privés Instagram', 'Dès qu’un message arrive. Par compte : page Comptes.'],
  ['storage', 'Stockage Drive', 'Presque plein (90 %) ou plein.'],
].filter(([k]) => FEATURES.comments || (k !== 'comments' && k !== 'messages')) as [keyof PushPrefs, string, string][]

export default function NotificationSettings() {
  const { c } = useTheme()
  const [ok, toast] = useSaved()
  const [push, setPush] = useState<PushState | null>(null)
  const [pushMsg, setPushMsg] = useState<string | null>(null)
  useEffect(() => { getPush().then(setPush).catch(() => setPush(null)) }, [])
  const toggleAll = async (on: boolean) => {
    setPushMsg(null)
    if (on) {
      const r = await enablePush()
      if (typeof r === 'string') setPushMsg(r)
      else { setPush(r); ok() }
    } else { setPush(await disablePush()); ok() }
  }
  const togglePref = async (k: keyof PushPrefs, v: boolean) => {
    if (!push) return
    setPush({ ...push, prefs: { ...push.prefs, [k]: v } })
    setPush(await setPushPrefs({ [k]: v })); ok()
  }
  const unsupported = pushUnsupported()

  return (
    <View style={{ flex: 1 }}>
    <Screen>
      <Card>
        <Row style={{ justifyContent: 'space-between' }}>
          <View style={{ flex: 1 }}><Txt bold>{push?.enabled ? t('Sur ce téléphone · activées') : t('Sur ce téléphone · désactivées')}</Txt><Txt small muted>{FEATURES.comments ? t('Publications, échecs, brouillons, commentaires.') : t('Publications, échecs, brouillons, stockage.')}</Txt></View>
          <Switch value={!!push?.enabled} onValueChange={toggleAll} disabled={!!unsupported} accessibilityLabel={t('Notifications sur ce téléphone')}
            trackColor={{ true: c.primary }} />
        </Row>
        {unsupported ? <Msg kind="info">{unsupported}</Msg> : null}
        {pushMsg ? <Msg kind="err">{pushMsg}</Msg> : null}
        {push?.enabled ? PREF_LABEL.map(([k, label, hint]) => (
          <View key={k} style={{ gap: space.sm }}>
            <Divider />
            <Row style={{ justifyContent: 'space-between' }}>
              <View style={{ flex: 1 }}><Txt>{t(label)}</Txt><Txt small muted>{t(hint)}</Txt></View>
              <Switch value={push.prefs[k] !== false} onValueChange={v => togglePref(k, v)} accessibilityLabel={t(label)} trackColor={{ true: c.primary }} />
            </Row>
          </View>
        )) : null}
      </Card>
      <Txt small muted center>{t('Activité (la cloche en haut de l’écran) garde toujours l’historique.')}</Txt>
    </Screen>
    {toast}
    </View>
  )
}
