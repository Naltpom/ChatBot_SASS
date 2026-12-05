import { FEATURES } from '../../lib/features'
import { Tabs, useRouter } from 'expo-router'
import { Pressable, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { PageTitle, HeaderActions } from '../../ui/ScopeBar'
import { SCOPED_TABS, visibleTabs } from '../../lib/nav-logic'
import { Icon, type IconName } from '../../ui/kit'
import { useTheme } from '../../ui/theme'
import { useRole, useSession } from '../../lib/session'
import { t } from '../../lib/i18n'
import { assistantAvailable } from '../../lib/assistant'
import { useUnread } from '../../lib/unread'
import { Launcher } from '../../features/apps/Launcher'
import { useAppsPrefs } from '../../features/apps/prefs'
import { APPS, homeMode, launcherCurrentApp } from '../../core/apps.ts'

const icon = (name: IconName) => ({ color }: { color: unknown }) => <Icon name={name} size={24} color={String(color)} />

export default function TabsLayout() {
  const { c } = useTheme()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const { canEdit } = useRole()
  const unread = useUnread()
  const { config } = useSession()
  const apps = config?.apps
  const { enabled: launcher } = useAppsPrefs()
  const shown = visibleTabs(homeMode(apps), { comments: FEATURES.comments, assistant: assistantAvailable })
  const href = (on: boolean) => (on ? undefined : null)
  const badge = {
    tabBarBadge: unread > 0 ? (unread > 99 ? '99+' : unread) : undefined,
    tabBarBadgeStyle: { backgroundColor: c.primary, color: c.onPrimary, fontSize: 11 },
  }
  return (
    <Tabs screenOptions={({ route }) => ({
      headerStyle: { backgroundColor: c.bg }, headerShadowVisible: false, headerTitleAlign: 'left',
      headerLeft: launcher ? () => <Launcher current={launcherCurrentApp(`/${route.name}`, apps, 'app')} /> : undefined,
      // Titre de la page ; puce « Afficher : … » dessous sur Planning, Stats et les vues des commentaires seulement.
      headerTitle: ({ children }) => <PageTitle title={children} scoped={(SCOPED_TABS as readonly string[]).includes(route.name)} />,
      headerRight: () => <HeaderActions />,
      tabBarActiveTintColor: c.primary, tabBarInactiveTintColor: c.muted,
      tabBarStyle: { backgroundColor: c.surface, borderTopColor: c.border, height: 58 + insets.bottom, paddingTop: 6 },
      tabBarLabelStyle: { fontSize: 11, fontWeight: '600' }, sceneStyle: { backgroundColor: c.bg },
    })}>
      {/* Barre du bas : Planning · Stats · « + » · Commentaires (compteur) · Assistant.
          Bibliothèque, comptes, partage et réglages sont dans la feuille « Moi » de l'avatar (en haut). */}
      <Tabs.Screen name="index" options={{ title: t('Planning'), tabBarIcon: icon('calendar'), href: href(shown.index) }} />
      <Tabs.Screen name="stats" options={{ title: t('Stats'), tabBarIcon: icon('chart'), href: href(shown.stats) }} />
      {/* Masqué par `href: null` et non par son seul bouton : sinon le routeur le garde parmi les onglets visibles et,
          quand l'onglet affiché est caché, bascule sur lui (redirection vers /new) au lieu de la Boîte. */}
      <Tabs.Screen name="publish" options={shown.publish ? {
        title: t('Planifier'), tabBarAccessibilityLabel: t('Nouvelle publication'),
        // Lecture seule : pas de bouton « + » (le rôle vient de l'espace affiché).
        tabBarButton: () => !canEdit ? null : (
          <Pressable onPress={() => router.push('/new')} accessibilityRole="button" accessibilityLabel={t('Nouvelle publication')}
            style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
            <View style={{ width: 52, height: 40, borderRadius: 14, backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
              <Icon name="plus" size={24} color={c.onPrimary} strokeWidth={2.4} />
            </View>
          </Pressable>
        ),
      } : { title: t('Planifier'), href: null }} />
      {/* Hors de la barre : ouvert par la feuille « Moi », la Bibliothèque et les notifications. */}
      <Tabs.Screen name="drafts" options={{ title: t('Brouillons'), href: null }} />
      {/* Hors de la barre : ouvert par le lanceur, les liens et les notifications. */}
      <Tabs.Screen name="clip" options={{ title: APPS.clip.name, href: null }} />
      <Tabs.Screen name="comments" options={{
        title: t('Commentaires'), tabBarIcon: icon('comment'), href: href(shown.comments), ...badge,
        tabBarAccessibilityLabel: unread > 0 ? t('Commentaires, {n} non lus', { n: unread }) : t('Commentaires'),
      }} />
      {/* Community seul : ses trois vues à la place des onglets de Content. */}
      <Tabs.Screen name="inbox" options={{
        title: t('Boîte'), tabBarIcon: icon('comment'), href: href(shown.inbox), ...badge,
        tabBarAccessibilityLabel: unread > 0 ? t('Boîte, {n} non lus', { n: unread }) : t('Boîte'),
      }} />
      <Tabs.Screen name="messages" options={{ title: t('Messages'), tabBarIcon: icon('users'), href: href(shown.messages) }} />
      <Tabs.Screen name="keyword" options={{ title: t('Mot-clé'), tabBarIcon: icon('search'), href: href(shown.keyword) }} />
      <Tabs.Screen name="assistant" options={{ title: t('Assistant'), tabBarIcon: icon('star'), href: href(shown.assistant) }} />
      <Tabs.Screen name="library" options={{ title: t('Bibliothèque'), tabBarIcon: icon('folder'), href: href(shown.library) }} />
    </Tabs>
  )
}
