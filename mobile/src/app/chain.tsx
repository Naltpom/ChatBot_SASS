// Chain Maker : présentation des automatisations à venir (Quand / Et si / Alors faire). Sans l'app ouverte à la
// personne : retour en arrière.
import { useRouter } from 'expo-router'
import { useEffect } from 'react'
import { View } from 'react-native'
import { useSession } from '../lib/session'
import { t } from '../lib/i18n'
import { AppTile } from '../features/apps/Launcher'
import { Card, H1, Icon, Row, Screen, Txt, type IconName } from '../ui/kit'
import { radius, space, useTheme } from '../ui/theme'
import { APPS, launcherHas } from '../core/apps.ts'

const STEPS: { label: string; text: string; icon: IconName }[] = [
  { label: 'Quand', text: 'Un déclencheur : une publication sort, un commentaire arrive, un compte est à reconnecter…', icon: 'bell' },
  { label: 'Et si', text: 'Des conditions : le compte, la plateforme, un mot dans le commentaire…', icon: 'search' },
  { label: 'Alors faire', text: 'Une action : répondre, prévenir quelqu’un, programmer une publication…', icon: 'bolt' },
]

export default function Chain() {
  const router = useRouter()
  const { c } = useTheme()
  const { ready, config } = useSession()
  const open = launcherHas(config?.apps, 'chain')
  useEffect(() => {
    if (!ready || open) return
    if (router.canGoBack()) router.back()
    else router.replace('/')
  }, [ready, open]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!open) return null
  const color = APPS.chain.color
  return (
    <Screen>
      <Row gap={space.md}>
        <AppTile id="chain" size={52} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <H1>{APPS.chain.name}</H1>
          <View style={{ alignSelf: 'flex-start', paddingHorizontal: 10, paddingVertical: 3, borderRadius: 12, backgroundColor: color }}>
            <Txt size={12} bold color="#fff">{t('Bientôt')}</Txt>
          </View>
        </View>
      </Row>
      <Txt muted>{t('Des automatisations simples : quand quelque chose arrive, Chapote s’en occupe.')}</Txt>
      <View style={{ gap: space.sm }}>
        {STEPS.map(s => (
          <Card key={s.label} style={{ borderLeftWidth: 4, borderLeftColor: color }}>
            <Row gap={space.md}>
              <View style={{ width: 36, height: 36, borderRadius: radius.md, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
                <Icon name={s.icon} size={18} color={color} />
              </View>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt bold color={color}>{t(s.label)}</Txt>
                <Txt small muted>{t(s.text)}</Txt>
              </View>
            </Row>
          </Card>
        ))}
      </View>
    </Screen>
  )
}
