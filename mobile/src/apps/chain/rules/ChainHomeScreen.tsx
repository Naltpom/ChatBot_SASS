// Chain Maker : liste des automatisations.
import { RulesScreen, useChainAccess } from './RulesScreen'

export default function Chain() {
  const open = useChainAccess()
  return open ? <RulesScreen /> : null
}
