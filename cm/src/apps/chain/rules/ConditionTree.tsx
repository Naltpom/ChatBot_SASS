// Conditions « Et si » : blocs, groupes « toutes » / « l'une » imbriqués et « non (…) ».
import { isBlock, type ConditionNode } from '../../../core/apps/chain/rules/chain.ts'
import type { Path } from '../../../core/apps/chain/rules/chain-form.ts'
import { t } from '../../../lib/i18n'
import BlockPicker from './BlockPicker'
import SchemaForm from './SchemaForm'
import { appendAt, blockFor, brickOf, getAt, removeAt, switchGroup, toggleNot } from '../../../core/apps/chain/rules/chain-editor.ts'
import type { EditorState } from './editor-logic'

const BTN = 'btn btn-ghost btn-sm'

function NotButton({ ed, path, negated }: { ed: EditorState; path: Path; negated: boolean }) {
  return (
    <button type="button" className={BTN} aria-pressed={negated} onClick={() => ed.change(toggleNot(ed.def, negated ? path.slice(0, -1) : path), true)}>
      {negated ? t('Ne plus inverser') : t('Inverser')}
    </button>
  )
}

function Node({ ed, path, negated = false }: { ed: EditorState; path: Path; negated?: boolean }) {
  const node = getAt(ed.def, path) as ConditionNode
  if (isBlock(node)) {
    return (
      <SchemaForm ed={ed} path={path} actions={<>
        {negated && <span className="chip-soft">{t('inversée')}</span>}
        <NotButton ed={ed} path={path} negated={negated} />
      </>} />
    )
  }
  if ('not' in node) return <Node ed={ed} path={[...path, 'not']} negated />
  const op = 'all' in node ? 'all' : 'any'
  return (
    <div className="col" style={{ gap: 8, padding: 12, border: '1px dashed var(--border-strong)', borderRadius: 14 }}>
      <div className="row" style={{ gap: 6 }}>
        {negated && <span className="chip-soft">{t('inversée')}</span>}
        <button type="button" className="btn btn-sm" onClick={() => ed.change(switchGroup(ed.def, path), true)}>
          {op === 'all' ? t('Toutes ces conditions') : t('L’une de ces conditions')}
        </button>
        <NotButton ed={ed} path={path} negated={negated} />
        <button type="button" className={`${BTN} btn-danger`} onClick={() => ed.change(removeAt(ed.def, path), true)}>{t('Retirer le groupe')}</button>
      </div>
      <ConditionTree ed={ed} listPath={[...path, op]} />
    </div>
  )
}

export default function ConditionTree({ ed, listPath }: { ed: EditorState; listPath: Path }) {
  const list = getAt(ed.def, listPath)
  const nodes = Array.isArray(list) ? (list as ConditionNode[]) : []
  const add = (key: string) => {
    const brick = brickOf(ed.catalog, key)
    if (brick) ed.change(appendAt(ed.def, listPath, blockFor(brick)))
  }
  return (
    <div className="col" style={{ gap: 10 }}>
      {nodes.map((node, i) => <Node key={`${ed.gen}-${i}-${'key' in node ? node.key : 'groupe'}`} ed={ed} path={[...listPath, i]} />)}
      <div className="row" style={{ gap: 8 }}>
        <BlockPicker catalog={ed.catalog} kind="condition" label={t('Ajouter une condition…')} onPick={add} />
        <button type="button" className="btn btn-sm" onClick={() => ed.change(appendAt(ed.def, listPath, { any: [] }))}>
          {t('Ajouter un groupe « l’une de »')}
        </button>
      </div>
    </div>
  )
}
