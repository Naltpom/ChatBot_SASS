// « Et si » : conditions toutes requises au premier niveau, groupes « toutes » ou « au moins une », et « non ».
import { View } from 'react-native'
import { t } from '../../../../lib/i18n'
import { Button, Card, Chip, IconButton, Row, Seg } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { isBlock, type ConditionNode } from '../../../../core/apps/chain/rules/chain.ts'
import type { Path } from '../../../../core/apps/chain/rules/chain-form.ts'
import { BlockCard, useEditor } from './SchemaFields'

type Op = 'all' | 'any'

function AddButtons({ path }: { path: Path }) {
  const ed = useEditor()
  return (
    <Row wrap>
      <Button small icon="plus" title={t('Ajouter une condition')} onPress={() => ed.pick('condition', block => ed.append(path, block))} />
      <Button small kind="ghost" icon="layers" title={t('Ajouter un groupe')} onPress={() => ed.append(path, { any: [] })} />
    </Row>
  )
}

function NodeView({ node, path, notPath }: { node: ConditionNode; path: Path; notPath?: Path }) {
  const { c } = useTheme()
  const ed = useEditor()
  const negated = !!notPath
  const toggleNot = <Chip label={t('Inverser')} selected={negated} onPress={() => ed.toggleNot(notPath ?? path)} />
  if (isBlock(node)) return <BlockCard path={path} block={node} negated={negated} actions={toggleNot} />
  if ('not' in node) return <NodeView node={node.not} path={[...path, 'not']} notPath={path} />
  const op: Op = 'all' in node ? 'all' : 'any'
  const children = 'all' in node ? node.all : node.any
  return (
    <Card style={{ gap: space.md }}>
      <Row gap={space.sm}>
        <View style={{ flex: 1 }}>
          <Seg<Op> label={t('Type de groupe')} value={op} options={[['all', t('Toutes')], ['any', t('Au moins une')]]}
            onChange={v => { if (v !== op) ed.switchGroup(path) }} />
        </View>
        <IconButton icon="trash" label={t('Retirer')} color={c.danger} onPress={() => ed.remove(path)} />
      </Row>
      <Row>{toggleNot}</Row>
      <View style={{ gap: space.sm, paddingLeft: space.md, borderLeftWidth: 2, borderColor: c.border }}>
        {children.map((child, i) => <NodeView key={`${ed.gen}-${i}`} node={child} path={[...path, op, i]} />)}
        <AddButtons path={[...path, op]} />
      </View>
    </Card>
  )
}

export function ConditionTree({ nodes }: { nodes: ConditionNode[] }) {
  const ed = useEditor()
  return (
    <View style={{ gap: space.sm }}>
      {nodes.map((node, i) => <NodeView key={`${ed.gen}-${i}`} node={node} path={['conditions', i]} />)}
      <AddButtons path={['conditions']} />
    </View>
  )
}
