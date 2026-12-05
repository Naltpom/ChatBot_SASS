// Chain Maker : une automatisation et son journal, ouverte depuis la liste ou par une notification « chain ».
import { useLocalSearchParams } from 'expo-router'
import { RuleScreen } from '../../features/chain/RuleScreen'
import { useChainAccess } from '../../features/chain/RulesScreen'

export default function ChainRule() {
  const open = useChainAccess()
  const { id = '' } = useLocalSearchParams<{ id: string }>()
  return open ? <RuleScreen id={Number(id)} /> : null
}
