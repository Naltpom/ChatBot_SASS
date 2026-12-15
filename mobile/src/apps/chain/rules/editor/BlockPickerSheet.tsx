// Choix d'une brique du catalogue de la personne pour un déclencheur, une condition ou une action.
import { useState } from 'react'
import { t } from '../../../../lib/i18n'
import { Card, Empty, SearchField, Sheet, Txt } from '../../../../ui/kit'
import type { Brick, BrickKind, Catalog } from '../../../../core/apps/chain/rules/chain.ts'
import { pickable } from '../../../../core/apps/chain/rules/chain-editor.ts'
import { PICKER_TITLE } from './editor-logic.ts'

const matches = (b: Brick, q: string) => !q || `${b.label} ${b.summary} ${b.provider}`.toLowerCase().includes(q.toLowerCase())

export function BlockPickerSheet({ kind, catalog, onPick, onClose }: {
  kind: BrickKind | null
  catalog: Catalog
  onPick: (brick: Brick) => void
  onClose: () => void
}) {
  const [q, setQ] = useState('')
  const [shown, setShown] = useState(kind)
  if (shown !== kind) { setShown(kind); if (kind) setQ('') }
  const bricks = kind ? pickable(catalog, kind).filter(b => matches(b, q.trim())) : []
  return (
    <Sheet visible={!!kind} title={kind ? t(PICKER_TITLE[kind]) : ''} onClose={onClose}>
      <SearchField value={q} onChangeText={setQ} />
      {!bricks.length ? <Empty title={t('Aucune brique disponible')} icon="bolt" bare /> : null}
      {bricks.map(b => (
        <Card key={b.key} onPress={() => onPick(b)} accessibilityLabel={b.label} style={{ gap: 2 }}>
          <Txt bold>{b.label}</Txt>
          <Txt small muted>{b.summary.replaceAll(/\{\w+\}/g, '…')}</Txt>
        </Card>
      ))}
    </Sheet>
  )
}
