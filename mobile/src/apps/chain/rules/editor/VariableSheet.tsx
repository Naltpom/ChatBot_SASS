// Variables compatibles avec un champ : sorties du déclencheur et des étapes précédentes.
import { t } from '../../../../lib/i18n'
import { Card, Sheet, Txt } from '../../../../ui/kit'
import { varTypeLabel, type Variable } from '../../../../core/apps/chain/rules/chain-form.ts'

export function VariableSheet({ vars, onPick, onClose }: {
  vars: Variable[] | null
  onPick: (name: string) => void
  onClose: () => void
}) {
  return (
    <Sheet visible={!!vars} title={t('Insérer une variable')} onClose={onClose}>
      {(vars ?? []).map(v => (
        <Card key={v.name} onPress={() => onPick(v.name)} accessibilityLabel={v.name} style={{ gap: 2 }}>
          <Txt bold selectable>{`{{${v.name}}}`}</Txt>
          <Txt small muted>{varTypeLabel(v, t)}</Txt>
        </Card>
      ))}
    </Sheet>
  )
}
