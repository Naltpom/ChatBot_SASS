// Ligne d'une limite de Clip Maker (core/apps/clip/jobs/clip-access.ts) : en petit texte, ou en message quand elle bloque ou prévient.
import type { QuotaLine } from '../../../../core/apps/clip/jobs/clip-access.ts'
import { t } from '../../../../lib/i18n'
import { Msg, Txt } from '../../../../ui/kit'

export function QuotaNote({ line }: { line: QuotaLine }) {
  const text = t(line.text, line.vars)
  if (line.tone === 'muted') return <Txt small muted>{text}</Txt>
  return <Msg kind={line.tone === 'danger' ? 'err' : 'warn'}>{text}</Msg>
}
