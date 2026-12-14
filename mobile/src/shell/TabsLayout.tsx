import { FEATURES } from '../lib/features'
import { Tabs, useRouter } from 'expo-router'
import type { BottomTabBarProps } from 'expo-router/js-tabs'
import { useEffect } from 'react'
import { PageTitle, HeaderActions } from '../shell/ScopeBar'
import { AppTabBar } from '../ui/AppTabBar'
import { activeHref, appBar, barApp, reachableTabs, SCOPED_TABS, TAB_NAMES, TAB_TITLES, type TabName } from '../lib/nav-logic'
import { APPS as MANIFESTS } from '../apps/index.ts'
import { useTheme } from '../ui/theme'
import { useRole, useSession } from '../lib/session'
import { isSuperadmin } from '../lib/api-accounts'
import { t } from '../lib/i18n'
import { assistantAvailable } from '../lib/assistant'
import { useCounters } from '../lib/counters'
import { useUnread } from '../lib/unread'
import { Launcher } from '../shell/Launcher'
import { rememberOpenedApp, useAppsPrefs, useOpenedApp } from '../features/apps/prefs'
import { launcherApps, launcherCurrentApp } from '../core/socle/apps.ts'

const BAR_OPTS = { comments: FEATURES.comments, assistant: assistantAvailable }
/** Onglets de toutes les apps, dans l'ordre de TAB_NAMES. */
const TABS = MANIFESTS.flatMap(a => a.tabs).sort((x, y) => TAB_NAMES.indexOf(x.name) - TAB_NAMES.indexOf(y.name))

/** Barre de l'app ouverte : celle de la route affichée, ou de l'app d'où l'on vient sur un écran partagé. */
function Bar({ state, insets }: BottomTabBarProps) {
  const router = useRouter()
  const { canEdit } = useRole()
  const { config, me } = useSession()
  const { drafts } = useCounters()
  const unread = useUnread()
  const opened = useOpenedApp()
  const route = state.routes[state.index]
  const { app, remember } = barApp(route.name, config, opened)
  useEffect(() => { if (remember && app !== opened) rememberOpenedApp(app) }, [app, opened, remember])
  const entries = appBar(app, { ...BAR_OPTS, clipAdmin: isSuperadmin(me) })
  return (
    <AppTabBar entries={entries} active={activeHref(entries, route.name, route.params)} counts={{ drafts, unread }} canEdit={canEdit}
      bottomInset={insets.bottom}
      onOpen={e => (e.name === 'publish' ? router.push('/new') : router.navigate(e.href as never))} />
  )
}

export default function TabsLayout() {
  const { c } = useTheme()
  const { config } = useSession()
  const apps = config?.apps
  const { enabled: launcher } = useAppsPrefs()
  const opened = useOpenedApp()
  // Rien de masqué tant que /config n'a pas répondu : un lien vers Clip serait renvoyé à Planning.
  const reachable = config ? reachableTabs(launcherApps(apps), BAR_OPTS) : null
  const href = (name: TabName) => (!reachable || reachable.includes(name) ? undefined : null)
  return (
    // Un seul navigateur pour toutes les apps (une seule conversation de l'Assistant) ; le retour d'Android quitte
    // l'app sans rouvrir l'onglet précédent, donc l'app précédente.
    <Tabs backBehavior="none" tabBar={props => <Bar {...props} />} screenOptions={({ route }) => ({
      headerStyle: { backgroundColor: c.bg }, headerShadowVisible: false, headerTitleAlign: 'left',
      headerLeft: launcher ? () => <Launcher current={launcherCurrentApp(`/${route.name}`, apps, 'app', opened)} /> : undefined,
      // Titre de la page ; puce « Afficher : … » dessous sur les onglets de SCOPED_TABS seulement.
      headerTitle: ({ children }) => <PageTitle title={children} scoped={(SCOPED_TABS as readonly string[]).includes(route.name)} />,
      headerRight: () => <HeaderActions />,
      sceneStyle: { backgroundColor: c.bg },
    })}>
      {/* index d'abord, jamais masqué : route d'arrivée, et repli d'expo-router pour l'adresse d'un onglet masqué. */}
      {TABS.map(({ name, hideable, raw }) => (
        <Tabs.Screen key={name} name={name} options={{ title: raw ? TAB_TITLES[name] : t(TAB_TITLES[name]), ...(hideable ? { href: href(name) } : {}) }} />
      ))}
    </Tabs>
  )
}
