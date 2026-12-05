// Portail des apps, ouvert au lancement (première fois, app nouvelle, ou « Choisir à chaque ouverture ») : les apps
// disponibles, « Nouveau » sur celles pas encore vues, et la case qui retient le choix pour les ouvertures suivantes.
import { useRouter } from 'expo-router'
import { useEffect, useRef, useState } from 'react'
import { Pressable, View } from 'react-native'
import { useAppsPrefs } from '../features/apps/prefs'
import { APP_HINT, AppTile, openApp } from '../features/apps/Launcher'
import { t } from '../lib/i18n'
import { H1, Icon, Row, Screen, Txt } from '../ui/kit'
import { radius, space, useTheme } from '../ui/theme'
import { APPS, launcherApps, launcherNewApps, launcherSeenAfterPortal, type AppId, type AppsOpen } from '../core/apps.ts'

export default function Portal() {
  const router = useRouter()
  const { c } = useTheme()
  const { apps, prefs, save } = useAppsPrefs()
  // « Nouveau » d'après les apps vues à l'arrivée sur le portail, avant que `seen` ne soit mis à jour.
  const fresh = useRef<AppId[] | null>(null)
  if (prefs && !fresh.current) fresh.current = launcherNewApps(prefs, apps)
  const [remember, setRemember] = useState<boolean | null>(null)
  const keepChoice = remember ?? prefs?.open !== 'portal'

  const seen = launcherSeenAfterPortal(apps)
  const marked = useRef(false)
  useEffect(() => {
    if (!prefs || marked.current) return
    marked.current = true
    if (seen.length !== prefs.seen.length || seen.some(id => !prefs.seen.includes(id))) save({ seen }).catch(() => {})
  }, [prefs]) // eslint-disable-line react-hooks/exhaustive-deps -- seen recalculé à chaque rendu et save omis : marked limite l'écriture à la première lecture des préférences

  const choose = (id: AppId) => {
    const open: AppsOpen = !keepChoice ? 'portal' : !prefs || prefs.open === 'portal' ? 'last' : prefs.open
    save({ open, last: id, seen }).catch(() => {})
    openApp(router, id, apps, true)
  }

  return (
    <Screen>
      <View style={{ gap: space.xs }}>
        <H1>{t('Tes apps')}</H1>
        <Txt muted>{t('Choisis l’app à ouvrir. Tu passes de l’une à l’autre avec l’icône en haut à gauche.')}</Txt>
      </View>
      <View style={{ gap: space.sm }}>
        {launcherApps(apps).map(id => (
          <Pressable key={id} onPress={() => choose(id)} accessibilityRole="button"
            accessibilityLabel={fresh.current?.includes(id) ? t('{app}, nouveau. {usage}', { app: APPS[id].name, usage: t(APP_HINT[id]) }) : `${APPS[id].name}. ${t(APP_HINT[id])}`}
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: radius.lg,
              backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, borderLeftWidth: 4, borderLeftColor: APPS[id].color, opacity: pressed ? 0.7 : 1 })}>
            <AppTile id={id} size={44} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Row gap={6}>
                <Txt bold numberOfLines={1} style={{ flexShrink: 1 }}>{APPS[id].name}</Txt>
                {fresh.current?.includes(id) ? (
                  <View style={{ paddingHorizontal: 8, paddingVertical: 2, borderRadius: 10, backgroundColor: APPS[id].color }}>
                    <Txt size={11} bold color="#fff">{t('Nouveau')}</Txt>
                  </View>
                ) : null}
              </Row>
              <Txt small muted numberOfLines={2}>{t(APP_HINT[id])}</Txt>
            </View>
            <Icon name={'site' in APPS[id].appHome ? 'external' : 'right'} size={18} color={c.muted} />
          </Pressable>
        ))}
      </View>
      <Pressable onPress={() => setRemember(!keepChoice)} accessibilityRole="checkbox" accessibilityState={{ checked: keepChoice }}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48, opacity: pressed ? 0.6 : 1 })}>
        <View style={{ width: 24, height: 24, borderRadius: 6, borderWidth: 2, borderColor: keepChoice ? c.primary : c.borderStrong,
          backgroundColor: keepChoice ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
          {keepChoice ? <Icon name="check" size={16} color={c.onPrimary} strokeWidth={2.6} /> : null}
        </View>
        <View style={{ flex: 1 }}>
          <Txt>{t('À l’ouverture, aller directement à la dernière app utilisée')}</Txt>
          <Txt size={12} muted>{t('Décoché : ce choix s’affiche à chaque ouverture. Modifiable dans Réglages › Apps.')}</Txt>
        </View>
      </Pressable>
    </Screen>
  )
}
