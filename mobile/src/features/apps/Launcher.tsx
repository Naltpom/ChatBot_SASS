// Lanceur des apps de cm, à gauche du titre des onglets : l'icône de l'app ouverte et une flèche ouvrent la feuille
// « Tes apps ». Rien à moins de 2 espaces (la maison compte pour un).
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { openOnSite } from '../admin/ui'
import { appTarget } from '../../lib/nav-logic'
import { t } from '../../lib/i18n'
import { Icon, Row, Sheet, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { APPS, launcherApps, type AppId, type AppsConfig } from '../../core/apps.ts'
import { useAppsPrefs } from './prefs'

/** Ce que fait chaque app, sous son nom. */
export const APP_HINT: Record<AppId, string> = {
  content: 'Planning, publication et statistiques',
  community: 'Commentaires, messages et mots-clés',
  clip: 'Montage de vidéos courtes',
  chain: 'Automatisations',
}

type AppRouter = ReturnType<typeof useRouter>

/** Ouvre une app. `fromScreen` : appelé depuis un écran posé sur les onglets, qui se ferme d'abord. */
export function openApp(router: AppRouter, id: AppId, apps: Partial<AppsConfig> | null | undefined, fromScreen = false) {
  const target = appTarget(id, apps)
  if ('screen' in target) {
    if (fromScreen) router.replace(target.screen as never)
    else router.push(target.screen as never)
    return
  }
  if (fromScreen && router.canGoBack()) router.back()
  if ('tab' in target) router.navigate(target.tab as never)
  else openOnSite(target.site).catch(() => {})
}

/** Carré de couleur de l'app avec son icône. */
export function AppTile({ id, size = 36 }: { id: AppId; size?: number }) {
  const app = APPS[id]
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.28, backgroundColor: app.color, alignItems: 'center', justifyContent: 'center' }}>
      <Icon name={app.icon} size={Math.round(size * 0.55)} color="#fff" />
    </View>
  )
}

export function Launcher({ current }: { current: AppId }) {
  const router = useRouter()
  const { c } = useTheme()
  const { apps, enabled, prefs, save } = useAppsPrefs()
  const [open, setOpen] = useState(false)
  if (!enabled) return null
  const choose = (id: AppId) => {
    setOpen(false)
    if (prefs?.last !== id) save({ last: id }).catch(() => {})
    openApp(router, id, apps)
  }
  return (
    <>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button"
        accessibilityLabel={t('{app}. Changer d’app', { app: APPS[current].name })}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 2, minHeight: 44, paddingLeft: space.md, paddingRight: 4, opacity: pressed ? 0.6 : 1 })}>
        <AppTile id={current} size={28} />
        <Icon name="down" size={14} color={c.muted} />
      </Pressable>
      <Sheet visible={open} title={t('Tes apps')} onClose={() => setOpen(false)}>
        <View style={{ gap: 2 }}>
          {launcherApps(apps).map(id => {
            const on = id === current
            return (
              <Pressable key={id} onPress={() => choose(id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
                accessibilityLabel={`${APPS[id].name}. ${t(APP_HINT[id])}`}
                style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 4,
                  borderRadius: radius.md, backgroundColor: on ? c.surface2 : 'transparent', opacity: pressed ? 0.6 : 1 })}>
                <AppTile id={id} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Txt bold numberOfLines={1}>{APPS[id].name}</Txt>
                  <Row gap={4}>
                    <Txt small muted numberOfLines={1} style={{ flexShrink: 1 }}>{t(APP_HINT[id])}</Txt>
                    {'site' in APPS[id].appHome ? <Icon name="external" size={12} color={c.muted} /> : null}
                  </Row>
                </View>
                {on ? <Icon name="check" size={18} color={APPS[id].color} /> : null}
              </Pressable>
            )
          })}
        </View>
      </Sheet>
    </>
  )
}
