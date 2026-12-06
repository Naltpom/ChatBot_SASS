// Chain Maker : une automatisation et son journal, ouverte depuis la liste ou par une notification « chain ».
import { Stack, useLocalSearchParams, useRoute, useRouter } from 'expo-router'
import { useNavigationState } from 'expo-router/react-navigation'
import { t } from '../../lib/i18n'
import { hasScreenBelow } from '../../lib/nav-logic'
import { IconButton } from '../../ui/kit'
import { RuleScreen } from '../../features/chain/RuleScreen'
import { useChainAccess, useChainBackTitle } from '../../features/chain/RulesScreen'

export default function ChainRule() {
  const router = useRouter()
  const { key } = useRoute()
  const below = useNavigationState(stack => hasScreenBelow(stack, key))
  const open = useChainAccess()
  const backTitle = useChainBackTitle()
  const { id = '' } = useLocalSearchParams<{ id: string }>()
  if (!open) return null
  // Sans écran dessous (lien ouvert à froid), la flèche mène à la liste. Une notification touchée app fermée pose
  // la fiche sur les onglets : le retour revient à l'onglet ouvert dessous.
  const headerLeft = below
    ? undefined
    : () => <IconButton icon="left" label={t('Automatisations')} onPress={() => router.replace('/chain')} />
  return (
    <>
      <Stack.Screen options={{ headerLeft, headerBackTitle: backTitle }} />
      <RuleScreen id={Number(id)} />
    </>
  )
}
