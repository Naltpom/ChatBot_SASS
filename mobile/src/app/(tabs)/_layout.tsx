import { FEATURES } from '../../lib/features'
import { Tabs, useRouter } from 'expo-router'
import { Pressable, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { PageTitle, HeaderActions } from '../../ui/ScopeBar'
import { SCOPED_TABS } from '../../lib/nav-logic'
import { Icon, type IconName } from '../../ui/kit'
import { useTheme } from '../../ui/theme'
import { useRole } from '../../lib/session'
import { t } from '../../lib/i18n'
import { assistantAvailable } from '../../lib/assistant'
import { useUnread } from '../../lib/unread'
import { useWide } from '../../ui/layout'

const icon = (name: IconName) => ({ color }: { color: unknown }) => <Icon name={name} size={24} color={String(color)} />

export default function TabsLayout() {
  const { c } = useTheme()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const { canEdit } = useRole()
  const unread = useUnread()
  // Web à partir de 1 024 px : la barre latérale (features/AppFrame.web.tsx) remplace la barre du bas.
  const wide = useWide()
  return (
    <Tabs screenOptions={({ route }) => ({
      headerStyle: { backgroundColor: c.bg }, headerShadowVisible: false, headerTitleAlign: 'left',
      // Titre de la page ; puce « Afficher : … » dessous sur Planning, Stats et Commentaires seulement.
      headerTitle: ({ children }) => <PageTitle title={children} scoped={(SCOPED_TABS as readonly string[]).includes(route.name)} />,
      headerRight: () => <HeaderActions />,
      tabBarActiveTintColor: c.primary, tabBarInactiveTintColor: c.muted,
      tabBarStyle: wide ? { display: 'none' } : { backgroundColor: c.surface, borderTopColor: c.border, height: 58 + insets.bottom, paddingTop: 6 },
      tabBarLabelStyle: { fontSize: 11, fontWeight: '600' }, sceneStyle: { backgroundColor: c.bg },
    })}>
      {/* Barre du bas : Planning · Stats · « + » · Commentaires (compteur) · Assistant.
          Bibliothèque, comptes, partage et réglages sont dans la feuille « Moi » de l'avatar (en haut). */}
      <Tabs.Screen name="index" options={{ title: t('Planning'), tabBarIcon: icon('calendar') }} />
      <Tabs.Screen name="stats" options={{ title: t('Stats'), tabBarIcon: icon('chart') }} />
      <Tabs.Screen name="publish" options={{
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
      }} />
      <Tabs.Screen name="comments" options={{
        title: t('Commentaires'), tabBarIcon: icon('comment'), href: FEATURES.comments ? undefined : null,
        tabBarBadge: unread > 0 ? (unread > 99 ? '99+' : unread) : undefined,
        tabBarBadgeStyle: { backgroundColor: c.primary, color: c.onPrimary, fontSize: 11 },
        tabBarAccessibilityLabel: unread > 0 ? t('Commentaires, {n} non lus', { n: unread }) : t('Commentaires'),
      }} />
      <Tabs.Screen name="assistant" options={{ title: t('Assistant'), tabBarIcon: icon('star'), href: assistantAvailable ? undefined : null }} />
      <Tabs.Screen name="library" options={{ title: t('Bibliothèque'), tabBarIcon: icon('folder'), href: assistantAvailable ? null : undefined }} />
    </Tabs>
  )
}
