// Formulaires « Modifier » d'une cible : case « Appliquer aussi aux autres plateformes » (décochée), puis les autres
// plateformes du post, cochées sauf celles qui ne se modifient plus. Logique : core/apply-others.ts.
import { useMemo, useState } from 'react'
import { View } from 'react-native'
import type { Target } from '../../lib/api'
import { t } from '../../lib/i18n'
import { appliedSummary, initialPicked, otherChoices, type AppliedOther, type OtherChoice } from '../../core/apply-others.ts'
import { space } from '../../ui/theme'
import { Check } from './ui'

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
    <View style={{ gap: space.sm }}>
      <Check label={t('Appliquer aussi aux autres plateformes')} checked={on} disabled={busy} onChange={setOn}
        hint={on ? t('Le texte, le titre, l’heure et l’image de la miniature modifiés ici ; le texte commun de la publication suit.') : undefined} />
      {on ? (
        <View style={{ gap: space.xs, paddingLeft: space.lg }}>
          {choices.map(c => (
            <Check key={c.id} label={c.name} checked={!c.reason && picked.includes(c.id)} disabled={busy || !!c.reason}
              hint={c.reason ? t(c.reason) : undefined} onChange={v => toggle(c.id, v)} />
          ))}
        </View>
      ) : null}
    </View>
  )
}
