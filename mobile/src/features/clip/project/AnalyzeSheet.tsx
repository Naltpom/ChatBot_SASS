// « Nouvelle sélection » : nouvelles options, nouvelle consigne et programmation automatique ; la transcription est
// gardée, la sélection et le rendu recommencent.
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import type { LaunchSettings, Options } from '../../../core/clip.ts'
import { launchMode, launchOptions } from '../../../core/clip-jobs.ts'
import { claudeReady } from '../../../core/clip-access.ts'
import { t } from '../../../lib/i18n'
import { Button, Msg, Sheet, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { clipError, reanalyze } from '../api'
import type { ProjectSheetProps } from '../contracts'
import { OptionsForm, useAutoSchedule } from '../parts/OptionsForm'

/** `settings` null (pas encore lus) : clé Anthropic supposée présente. */
export function AnalyzeSheet({ visible, job, settings, onClose, onJob }: ProjectSheetProps & { settings: LaunchSettings | null }) {
  const [o, setO] = useState<Options>({ ...job.options, instructions: '' })
  const hasKey = !settings || claudeReady(settings)
  const auto = useAutoSchedule(visible && launchMode(o, hasKey) === 'ai')
  const [sending, setSending] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (visible) { setO({ ...job.options, instructions: '' }); setErr('') } }, [visible]) // eslint-disable-line react-hooks/exhaustive-deps -- job.options lu à l'ouverture seulement : une relecture du projet n'efface pas la saisie en cours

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
