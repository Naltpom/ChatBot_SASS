// Coût de Claude pour un projet (ou au total) : montant, puis détail par modèle et par outil.
import { View } from 'react-native'
import { costRows, type CostRow } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { fmtUsd } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Card, Row, Txt } from '../../../../ui/kit'
import type { CostCardProps } from '../contracts'
import { kTokens } from './parts-logic'

const calls = (n: number) => (n > 1 ? t('{n} appels', { n }) : t('{n} appel', { n }))

function CostLine({ row }: { row: CostRow }) {
  const detail = row.kind === 'model'
    ? t('{calls} · {input} k + {output} k jetons', { calls: calls(row.calls), input: kTokens(row.input), output: kTokens(row.output) })
    : calls(row.calls)
  return (
    <Row style={{ alignItems: 'flex-start' }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt small muted={row.kind === 'tool'} numberOfLines={1}>{t(row.label)}</Txt>
        <Txt size={12} muted>{detail}</Txt>
      </View>
      <Txt small bold={row.kind === 'model'} muted={row.kind === 'tool'} style={{ fontVariant: ['tabular-nums'] }}>{fmtUsd(row.usd)}</Txt>
    </Row>
  )
}

export function CostCard({ costs, title }: CostCardProps) {
  if (!costs || !costs.calls) return null
  return (
    <Card>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt small bold style={{ flex: 1 }}>{title ?? t('Coût IA de ce projet')}</Txt>
        <Txt size={20} bold style={{ fontVariant: ['tabular-nums'] }}>{fmtUsd(costs.usd)}</Txt>
      </Row>
      {costRows(costs).map(r => <CostLine key={`${r.kind}:${r.key}`} row={r} />)}
    </Card>
  )
}
