// « Alors faire » : étapes dans l'ordre, et sous-étapes des blocs de contrôle (si oui, sinon, pour chaque élément).
import { View } from 'react-native'
import { t } from '../../../../lib/i18n'
import { Button, Label } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import type { Block } from '../../../../core/apps/chain/rules/chain.ts'
import { SLOT_LABEL, slotsOf, type Path } from '../../../../core/apps/chain/rules/chain-form.ts'
import { BlockCard, useEditor } from './SchemaFields'

function StepItem({ path, block, index, count }: { path: Path; block: Block; index: number; count: number }) {
  const { c } = useTheme()
  const ed = useEditor()
  return (
    <BlockCard path={path} block={block} actions={count > 1 ? <>
      <Button small kind="ghost" title={t('Plus haut')} disabled={index === 0} onPress={() => ed.move(path, -1)} />
      <Button small kind="ghost" title={t('Plus bas')} disabled={index === count - 1} onPress={() => ed.move(path, 1)} />
    </> : null}>
      {slotsOf(block).map(slot => (
        <View key={slot} style={{ gap: space.sm, paddingLeft: space.md, borderLeftWidth: 2, borderColor: c.border }}>
          <Label>{t(SLOT_LABEL[slot])}</Label>
          <StepList path={[...path, slot]} steps={block[slot] ?? []} />
        </View>
      ))}
    </BlockCard>
  )
}

export function StepList({ path, steps }: { path: Path; steps: Block[] }) {
  const ed = useEditor()
  return (
    <View style={{ gap: space.sm }}>
      {steps.map((block, i) => (
        <StepItem key={`${ed.gen}-${i}`} path={[...path, i]} block={block} index={i} count={steps.length} />
      ))}
      <Button small icon="plus" title={t('Ajouter une action')} style={{ alignSelf: 'flex-start' }}
        onPress={() => ed.pick('action', block => ed.append(path, block))} />
    </View>
  )
}
