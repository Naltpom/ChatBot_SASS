// Formulaires « Modifier » d'une cible : case « Appliquer aussi aux autres plateformes » (décochée), puis les autres
// plateformes du post, cochées sauf celles qui ne se modifient plus. Logique : core/apply-others.ts.
import { useMemo, useState } from 'react'
import { View } from 'react-native'
import { patchTarget, type Target } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { appliedSummary, initialPicked, otherChoices, othersToSend, type OtherChoice } from '../../../core/apps/content/composer/apply-others.ts'
import { space } from '../../../ui/theme'
import { Check } from '../../../ui/choices'

type PatchBody = Parameters<typeof patchTarget>[1]

export interface ApplyOthersState {
  choices: OtherChoice[]
  on: boolean; setOn: (on: boolean) => void
  picked: number[]; setPicked: (ids: number[]) => void
  /** PATCH /targets/{id} de la cible, avec les plateformes cochées ; rend les lignes du résumé à montrer. */
  save: (body: PatchBody) => Promise<string[]>
}

export function useApplyOthers(sourceId: number, targets: readonly Target[] | null | undefined): ApplyOthersState {
  const choices = useMemo(() => otherChoices(sourceId, targets ?? []), [sourceId, targets])
  const [on, turn] = useState(false)
  const [picked, setPicked] = useState<number[]>([])
  const setOn = (v: boolean) => { if (v) setPicked(initialPicked(choices)); turn(v) }
  const save = async (body: PatchBody) => {
    const r = await patchTarget(sourceId, { ...body, others: othersToSend(on, picked) })
    return r.others ? appliedSummary(r.others, choices, t) : []
  }
  return { choices, on, setOn, picked, setPicked, save }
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
            <Check key={c.id} label={c.name} checked={picked.includes(c.id)} disabled={busy || !!c.reason}
              hint={c.reason ? t(c.reason) : undefined} onChange={v => toggle(c.id, v)} />
          ))}
        </View>
      ) : null}
    </View>
  )
}
