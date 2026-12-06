// Chain Maker : éditeur d'une automatisation (?id= pour la modifier, ?modele= pour partir d'un modèle).
import { Stack, useLocalSearchParams } from 'expo-router'
import { EditorScreen } from '../../features/chain/editor/EditorScreen'
import { ruleIdParam } from '../../features/chain/editor/editor-logic.ts'
import { useChainAccess, useChainBackTitle } from '../../features/chain/RulesScreen'

export default function ChainEdit() {
  const open = useChainAccess()
  const backTitle = useChainBackTitle()
  const { id, modele } = useLocalSearchParams<{ id?: string; modele?: string }>()
  if (!open) return null
  return (
    <>
      <Stack.Screen options={{ headerBackTitle: backTitle }} />
      <EditorScreen id={ruleIdParam(id)} modele={modele || undefined} />
    </>
  )
}
