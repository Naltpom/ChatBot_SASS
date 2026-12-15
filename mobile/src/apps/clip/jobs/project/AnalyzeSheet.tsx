// « Nouvelle sélection » : nouvelles options, nouvelle consigne et programmation automatique ; la transcription est
// gardée, la sélection et le rendu recommencent.
import { useState } from 'react'
import { View } from 'react-native'
import type { LaunchSettings, Options } from '../../../../core/apps/clip/jobs/clip.ts'
import { launchMode, launchOptions } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { claudeReady } from '../../../../core/apps/clip/jobs/clip-access.ts'
import { t } from '../../../../lib/i18n'
import { useChanged } from '../../../../lib/hooks'
import { Button, Msg, Sheet, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { clipError, reanalyze } from '../../api'
import type { ProjectSheetProps } from '../contracts'
import { useAutoSchedule } from '../parts/AutoSchedule'
import { OptionsForm } from '../parts/OptionsForm'

/** `settings` null (pas encore lus) : clé Anthropic supposée présente. */
export function AnalyzeSheet({ visible, job, settings, onClose, onJob }: ProjectSheetProps & { settings: LaunchSettings | null }) {
  const [o, setO] = useState<Options>({ ...job.options, instructions: '' })
  const hasKey = !settings || claudeReady(settings)
  const auto = useAutoSchedule(visible && launchMode(o, hasKey) === 'ai')
  const [sending, setSending] = useState(false)
  const [err, setErr] = useState('')
  const visibleChanged = useChanged(visible)
  if (visibleChanged && visible) { setO({ ...job.options, instructions: '' }); setErr('') }

  const run = async () => {
    if (auto.blocked) return
    setSending(true); setErr('')
    try {
      onJob(await reanalyze(job.id, launchOptions(o, { hasKey, auto: auto.payload() })))
      onClose()
    } catch (e) { setErr(clipError(e)) } finally { setSending(false) }
  }

  return (
    <Sheet visible={visible} title={t('Nouvelle sélection')} onClose={onClose}
      footer={(
        <View style={{ gap: space.sm }}>
          {err ? <Msg kind="err">{err}</Msg> : null}
          <Button kind="primary" icon="bolt" title={t('Relancer la sélection')} onPress={run} loading={sending} disabled={auto.blocked} />
        </View>
      )}>
      <Txt small muted>{t('Les clips actuels sont remplacés. La transcription est gardée : seule la sélection et le rendu recommencent.')}</Txt>
      <OptionsForm value={o} onChange={setO} settings={settings} duration={job.source.duration || job.media?.duration || null} auto={auto}
        source={job.source.kind === 'url' ? job.source : null} jobId={job.id} disabled={sending} />
    </Sheet>
  )
}
