// « Nouvelle sélection » : nouvelles options et nouvelle consigne ; la transcription est gardée, la sélection et le
// rendu recommencent.
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import type { Options } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { Button, Msg, Sheet, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { clipError, reanalyze } from '../api'
import type { ProjectSheetProps } from '../contracts'
import { OptionsForm } from '../parts/OptionsForm'

export function AnalyzeSheet({ visible, job, onClose, onJob }: ProjectSheetProps) {
  const [o, setO] = useState<Options>({ ...job.options, instructions: '' })
  const [sending, setSending] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (visible) { setO({ ...job.options, instructions: '' }); setErr('') } }, [visible]) // eslint-disable-line react-hooks/exhaustive-deps -- job.options lu à l'ouverture seulement : une relecture du projet n'efface pas la saisie en cours

  const run = async () => {
    setSending(true); setErr('')
    try {
      onJob(await reanalyze(job.id, o))
      onClose()
    } catch (e) { setErr(clipError(e)) } finally { setSending(false) }
  }

  return (
    <Sheet visible={visible} title={t('Nouvelle sélection')} onClose={onClose}
      footer={(
        <View style={{ gap: space.sm }}>
          {err ? <Msg kind="err">{err}</Msg> : null}
          <Button kind="primary" icon="bolt" title={t('Relancer la sélection')} onPress={run} loading={sending} />
        </View>
      )}>
      <Txt small muted>{t('Les clips actuels sont remplacés. La transcription est gardée : seule la sélection et le rendu recommencent.')}</Txt>
      <OptionsForm value={o} onChange={setO} settings={null} duration={job.source.duration || job.media?.duration || null}
        source={job.source.kind === 'url' ? job.source : null} jobId={job.id} disabled={sending} />
    </Sheet>
  )
}
