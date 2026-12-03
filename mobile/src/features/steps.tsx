// En-tête commun des étapes de l'inscription : « Étape N sur M » et flèche de retour.
import { Stack, useRouter } from 'expo-router'
import type { ReactNode } from 'react'
import { View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { space, useTheme } from '../ui/theme'
import { useSession } from '../lib/session'
import { t } from '../lib/i18n'
import { IconButton } from '../ui/kit'
import { useContentBox } from '../ui/layout'

/** Mes propres comptes (pas ceux des groupes partagés avec moi). */
export function useOwnAccounts() {
  const { accounts } = useSession()
  return accounts.filter(a => a.mine !== false)
}

/** Aucun compte, ni à moi ni partagé avec moi (liste lue) : les pages principales proposent alors « Connecter un compte ». */
export function useNoAccount(): boolean {
  const { me, ready, spaces } = useSession()
  return !!me && ready && spaces.length > 0 && spaces.every(s => !(s.accounts || 0))
}

/** Comptes visibles grâce à une invitation acceptée. */
export function useSharedAccounts() {
  const { accounts } = useSession()
  return accounts.filter(a => a.mine === false)
}

export function StepHeader({ n, backTo }: { n: number; backTo?: string }) {
  const router = useRouter()
  const back = () => (backTo ? router.replace(backTo as never) : router.canGoBack() ? router.back() : router.replace('/'))
  return <Stack.Screen options={{ title: '', headerShadowVisible: false, headerBackVisible: false, gestureEnabled: false,
    headerLeft: n > 1 ? () => <IconButton icon="left" label={t('Revenir à l’étape {n}', { n: n - 1 })} onPress={back} /> : () => null }} />
}

/** Bouton principal en bas de l'écran, à portée du pouce. */
export function StickyFooter({ children }: { children: ReactNode }) {
  const contentBox = useContentBox()
  const { c } = useTheme()
  const insets = useSafeAreaInsets()
  return (
    <View style={{ paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: insets.bottom + space.md, gap: space.sm,
      backgroundColor: c.bg, borderTopWidth: 1, borderTopColor: c.border }}>
      <View style={{ ...contentBox, gap: space.sm }}>{children}</View>
    </View>
  )
}
