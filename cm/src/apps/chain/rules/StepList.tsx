// Étapes « Alors faire » et sous-étapes des blocs de contrôle (`then`, `else`, `steps`), à tout niveau.
import type { Block } from '../../../core/apps/chain/rules/chain.ts'
import { SLOT_LABEL, slotsOf, type Path } from '../../../core/apps/chain/rules/chain-form.ts'
import { t } from '../../../lib/i18n'
import BlockPicker from './BlockPicker'
import SchemaForm from './SchemaForm'
import { appendAt, blockFor, brickOf, getAt } from '../../../core/apps/chain/rules/chain-editor.ts'
import type { EditorState } from './editor-logic'

export default function StepList({ ed, listPath }: { ed: EditorState; listPath: Path }) {
  const list = getAt(ed.def, listPath)
  const steps = Array.isArray(list) ? (list as Block[]) : []
  const add = (key: string) => {
    const brick = brickOf(ed.catalog, key)
    if (brick) ed.change(appendAt(ed.def, listPath, blockFor(brick)))
  }
  return (
    <div className="col" style={{ gap: 10 }}>
      {steps.map((step, i) => {
        const path = [...listPath, i]
        return (
          <SchemaForm key={`${ed.gen}-${i}-${step.key}`} ed={ed} path={path}>
            {slotsOf(step).map(slot => (
              <div key={slot} className="col" style={{ gap: 8, paddingLeft: 12, borderLeft: '3px solid var(--border)' }}>
                <span className="small strong">{t(SLOT_LABEL[slot])}</span>
                <StepList ed={ed} listPath={[...path, slot]} />
              </div>
            ))}
          </SchemaForm>
        )
      })}
      <BlockPicker catalog={ed.catalog} kind="action" label={t('Ajouter une action…')} onPick={add} />
    </div>
  )
}
