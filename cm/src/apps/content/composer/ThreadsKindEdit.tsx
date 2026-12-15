// Planning, « Modifier » sur une cible Threads sondage, texte long ou fil pas encore partie : heure, texte, et les
// choix, le texte long ou les suites, revérifiés par l'API (PATCH /targets/{id}).
import { useState } from 'react'
import type { CalendarItem, Target } from '../../../lib/api'
import { threadsKindLimits, type ThreadsTextKind } from '../../../core/apps/content/composer/threads-kinds'
import { Msg } from '../../../ui/ui'
import { num, toLocalInput } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { threadsKindFromOptions, threadsKindMessages, threadsKindPatch } from './threads-kind-logic'
import { ThreadsKindFields } from './ThreadsKindFields'
import { ApplyOthers, useApplyOthers } from './ApplyOthers'

interface Props {
  item: Extract<CalendarItem, { kind: 'target' }>
  kind: ThreadsTextKind
  /** Cibles du post (« Appliquer aussi aux autres plateformes »). */
  targets: readonly Target[]
  onDone: (applied: string[]) => void
  onCancel: () => void
}

export function ThreadsKindEdit({ item, kind, targets, onDone, onCancel }: Props) {
  const { config } = useSession()
  const limits = threadsKindLimits(config)
  const [start] = useState(() => toLocalInput(new Date(item.scheduled_at)))
  const [when, setWhen] = useState(start)
  const [text, setText] = useState(String(item.options.text ?? ''))
  const [value, setValue] = useState(() => threadsKindFromOptions(item.options, limits))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const problems = threadsKindMessages(kind, text, value, limits, t, num)
  const apply = useApplyOthers(item.id, targets)
  const save = async () => {
    setBusy(true); setErr('')
    const { scheduled_at, options } = threadsKindPatch(kind, new Date(when).toISOString(), text, value)
    try { onDone(await apply.save(when !== start ? { scheduled_at, options } : { options })) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 10 }}>
      <label className="field">{t('Date et heure')}<input className="input" type="datetime-local" value={when} disabled={busy} onChange={e => setWhen(e.target.value)} /></label>
      <ThreadsKindFields kind={kind} text={text} onText={setText} value={value} onChange={setValue} limits={limits} busy={busy} />
      <ApplyOthers state={apply} busy={busy} />
      {problems.length > 0 && <Msg kind="err">{problems[0]}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={onCancel}>{t('Annuler')}</button>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || problems.length > 0} onClick={save}>{t('Enregistrer')}</button>
      </div>
    </div>
  )
}
