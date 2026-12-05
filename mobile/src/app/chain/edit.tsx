// Chain Maker : éditeur d'une automatisation (?id= pour la modifier, ?modele= pour partir d'un modèle).
import { useLocalSearchParams } from 'expo-router'
import { EditorScreen } from '../../features/chain/editor/EditorScreen'
import { ruleIdParam } from '../../features/chain/editor/editor-logic.ts'
import { useChainAccess } from '../../features/chain/RulesScreen'

export default function ChainEdit() {
  const open = useChainAccess()
  const { id, modele } = useLocalSearchParams<{ id?: string; modele?: string }>()
  return open ? <EditorScreen id={ruleIdParam(id)} modele={modele || undefined} /> : null
}
