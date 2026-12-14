import { FEATURES } from '../../lib/features'
import { Tabs, useRouter } from 'expo-router'
import type { BottomTabBarProps } from 'expo-router/js-tabs'
import { useEffect } from 'react'
import { PageTitle, HeaderActions } from '../../ui/ScopeBar'
import { AppTabBar } from '../../ui/AppTabBar'
import { activeHref, appBar, barApp, reachableTabs, SCOPED_TABS, type TabName } from '../../lib/nav-logic'
import { useTheme } from '../../ui/theme'
import { useRole, useSession } from '../../lib/session'
import { isSuperadmin } from '../../lib/api-accounts'
import { t } from '../../lib/i18n'
import { assistantAvailable } from '../../lib/assistant'
import { useCounters } from '../../lib/counters'
import { useUnread } from '../../lib/unread'
import { Launcher } from '../../features/apps/Launcher'
import { rememberOpenedApp, useAppsPrefs, useOpenedApp } from '../../features/apps/prefs'
import { APPS, launcherApps, launcherCurrentApp } from '../../core/socle/apps.ts'

const BAR_OPTS = { comments: FEATURES.comments, assistant: assistantAvailable }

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
      {/* Jamais masqué : route d'arrivée, et repli d'expo-router pour l'adresse d'un onglet masqué. */}
      <Tabs.Screen name="index" options={{ title: t('Planning') }} />
      <Tabs.Screen name="stats" options={{ title: t('Stats'), href: href('stats') }} />
      <Tabs.Screen name="publish" options={{ title: t('Planifier'), href: href('publish') }} />
      <Tabs.Screen name="drafts" options={{ title: t('Brouillons'), href: href('drafts') }} />
      <Tabs.Screen name="clip" options={{ title: APPS.clip.name, href: href('clip') }} />
      <Tabs.Screen name="chain" options={{ title: APPS.chain.name, href: href('chain') }} />
      <Tabs.Screen name="inbox" options={{ title: t('Boîte'), href: href('inbox') }} />
      <Tabs.Screen name="comments" options={{ title: t('Boîte'), href: href('comments') }} />
      <Tabs.Screen name="keyword" options={{ title: t('Mots‑clés'), href: href('keyword') }} />
      <Tabs.Screen name="messages" options={{ title: t('Messages'), href: href('messages') }} />
      <Tabs.Screen name="assistant" options={{ title: t('Assistant'), href: href('assistant') }} />
      <Tabs.Screen name="library" options={{ title: t('Bibliothèque') }} />
    </Tabs>
  )
}
