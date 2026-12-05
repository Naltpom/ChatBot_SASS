// Lanceur des apps de cm, à gauche du titre des onglets : l'icône de l'app ouverte et une flèche ouvrent la feuille
// « Tes apps ». Rien à moins de 2 apps : chaque app compte, Content et Community en font deux. Les commentaires non
// lus y apparaissent : un point sur la tuile hors de Community, leur nombre sur la ligne de Community.
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { openOnSite } from '../admin/ui'
import { appTarget, launcherDot, launcherRowA11y, launcherTileA11y } from '../../lib/nav-logic'
import { t } from '../../lib/i18n'
import { useUnread } from '../../lib/unread'
import { countText } from '../../ui/AppTabBar'
import { Icon, Row, Sheet, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { APPS, launcherApps, type AppId } from '../../core/apps.ts'
import { rememberOpenedApp, useAppsPrefs } from './prefs'

/** Ce que fait chaque app, sous son nom. */
export const APP_HINT: Record<AppId, string> = {
  content: 'Planning, publication et statistiques',
  community: 'Commentaires, messages et mots-clés',
  clip: 'Montage de vidéos courtes',
  chain: 'Automatisations',
}

type AppRouter = ReturnType<typeof useRouter>

/** Ouvre une app sans empiler les apps : son onglet remplace l'app affichée. `fromScreen` : appelé depuis un écran
 *  posé sur les onglets, qui se ferme ; `dismissTo` revient alors au groupe d'onglets existant (`navigate` en
 *  empilerait un deuxième). Chain, écran poussé, s'empile sur les onglets ou remplace l'écran d'où l'on vient. */
export function openApp(router: AppRouter, id: AppId, fromScreen = false) {
  const target = appTarget(id)
  if ('site' in target) {
    if (fromScreen && router.canGoBack()) router.back()
    openOnSite(target.site).catch(() => {})
    return
  }
  rememberOpenedApp(id)
  if ('screen' in target) {
    if (fromScreen) router.replace(target.screen as never)
    else router.push(target.screen as never)
  } else if (fromScreen) router.dismissTo(target.tab as never)
  else router.navigate(target.tab as never)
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
  const unread = useUnread()
  const [open, setOpen] = useState(false)
  if (!enabled) return null
  const choose = (id: AppId) => {
    setOpen(false)
    if (prefs?.last !== id) save({ last: id }).catch(() => {})
    openApp(router, id)
  }
  const dot = launcherDot(unread, current, apps)
  const tile = launcherTileA11y(APPS[current].name, APPS.community.name, unread, dot)
  return (
    <>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={t(tile.key, tile.vars)}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 2, minHeight: 44, paddingLeft: space.md, paddingRight: 4, opacity: pressed ? 0.6 : 1 })}>
        <View>
          <AppTile id={current} size={28} />
          {dot ? (
            <View pointerEvents="none" style={{ position: 'absolute', top: -3, right: -3, width: 12, height: 12, borderRadius: 6,
              backgroundColor: c.primary, borderWidth: 2, borderColor: c.bg }} />
          ) : null}
        </View>
        <Icon name="down" size={14} color={c.muted} />
      </Pressable>
      <Sheet visible={open} title={t('Tes apps')} onClose={() => setOpen(false)}>
        <View style={{ gap: 2 }}>
          {launcherApps(apps).map(id => {
            const on = id === current
            const n = id === 'community' ? unread : 0
            const label = launcherRowA11y(APPS[id].name, t(APP_HINT[id]), n)
            return (
              <Pressable key={id} onPress={() => choose(id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
                accessibilityLabel={t(label.key, label.vars)}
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
                {n > 0 ? (
                  <View style={{ minWidth: 22, height: 22, paddingHorizontal: 6, borderRadius: 11, backgroundColor: c.primary,
                    alignItems: 'center', justifyContent: 'center' }}>
                    <Txt size={12} bold color={c.onPrimary}>{countText(n)}</Txt>
                  </View>
                ) : null}
                {on ? <Icon name="check" size={18} color={APPS[id].color} /> : null}
              </Pressable>
            )
          })}
        </View>
      </Sheet>
    </>
  )
}
