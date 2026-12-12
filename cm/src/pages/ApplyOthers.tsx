// Formulaires « Modifier » d'une cible : case « Appliquer aussi aux autres plateformes » (décochée), puis les autres
// plateformes du post, cochées sauf celles qui ne se modifient plus. Logique : core/apply-others.ts.
import { useMemo, useState } from 'react'
import type { Target } from '../api'
import { appliedSummary, initialPicked, otherChoices, type AppliedOther, type OtherChoice } from '../core/apply-others.ts'
import { t } from '../i18n'

export interface ApplyOthersState {
  choices: OtherChoice[]
  on: boolean; setOn: (on: boolean) => void
  picked: number[]; setPicked: (ids: number[]) => void
  /** `others` de PATCH /targets/{id} : absent quand la case est décochée ou qu'aucune plateforme n'est cochée. */
  others: number[] | undefined
  /** Lignes à montrer après l'enregistrement. */
  summary: (report: readonly AppliedOther[] | undefined) => string[]
}

export function useApplyOthers(sourceId: number, targets: readonly Target[] | null | undefined): ApplyOthersState {
  const choices = useMemo(() => otherChoices(sourceId, targets ?? []), [sourceId, targets])
  const [on, setOn] = useState(false)
  const [picked, setPicked] = useState(() => initialPicked(choices))
  const others = on && picked.length ? picked : undefined
  return { choices, on, setOn, picked, setPicked, others, summary: report => (others && report ? appliedSummary(report, choices, t) : []) }
}

export function ApplyOthers({ state, busy }: { state: ApplyOthersState; busy: boolean }) {
  const { choices, on, setOn, picked, setPicked } = state
  if (!choices.length) return null
  const toggle = (id: number, yes: boolean) => setPicked(yes ? [...picked, id] : picked.filter(x => x !== id))
  return (
    <fieldset className="col" style={{ gap: 6, border: 0, padding: 0, margin: 0 }}>
      <label className="row-nw small strong" style={{ gap: 8, minHeight: 32 }}>
        <input type="checkbox" checked={on} disabled={busy} onChange={e => setOn(e.target.checked)} />
        {t('Appliquer aussi aux autres plateformes')}
      </label>
      {on && (
        <div className="col" style={{ gap: 4, paddingLeft: 24 }}>
          <span className="field-hint">{t('Le texte, le titre, l’heure et l’image de la miniature modifiés ici ; le texte commun de la publication suit.')}</span>
          {choices.map(c => (
            <label key={c.id} className="row-nw small" style={{ gap: 8, minHeight: 32 }}>
              <input type="checkbox" checked={!c.reason && picked.includes(c.id)} disabled={busy || !!c.reason} onChange={e => toggle(c.id, e.target.checked)} />
              <span>{c.name}{c.reason && <span className="muted"> · {t(c.reason)}</span>}</span>
            </label>
          ))}
        </div>
      )}
    </fieldset>
  )
}
