// Boutons « MP4 » (partager ou enregistrer dans la galerie) et « HyperFrames » (projet HTML + GSAP partagé) d'un clip
// créé, avec la progression du téléchargement et ses erreurs.
import { useState } from 'react'
import { View } from 'react-native'
import { t } from '../../../../lib/i18n'
import { Button, Msg, Row, Txt } from '../../../../ui/kit'
import { showDialog } from '../../../../ui/dialog'
import { space } from '../../../../ui/theme'
import { clipError } from '../../api'
import type { ClipFileButtonsProps } from '../contracts'
import { downloadClipFileToShare, saveClipToGallery, shareClipFile, type ClipFile } from './files'

type Busy = { file: ClipFile; part: number | null } | null

export function ClipFileButtons({ jobId, clip, disabled }: ClipFileButtonsProps) {
  const [busy, setBusy] = useState<Busy>(null)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const off = disabled || clip.status !== 'done' || !!busy

  const run = async (file: ClipFile, task: (progress: (part: number) => void) => Promise<string | undefined> | Promise<void>) => {
    setBusy({ file, part: null }); setErr(''); setOk('')
    try {
      const done = await task(part => setBusy({ file, part }))
      if (done) setOk(done)
    } catch (e) { setErr(clipError(e)) } finally { setBusy(null) }
  }
  const share = (file: ClipFile) => run(file, async progress => {
    const uri = await downloadClipFileToShare(jobId, clip, file, progress)
    await shareClipFile(uri, file)
  })
  const save = () => run('clip.mp4', async progress => {
    await saveClipToGallery(jobId, clip, progress)
    return t('Clip enregistré dans la galerie.')
  })
  const askMp4 = () => showDialog(t('Clip MP4'), t('Que faire du fichier ?'), [
    { text: t('Partager'), onPress: () => { share('clip.mp4') } },
    { text: t('Enregistrer dans la galerie'), onPress: () => { save() } },
    { text: t('Annuler'), style: 'cancel' },
  ])

  return (
    <View style={{ gap: space.sm }}>
      <Row wrap>
        <Button small kind="primary" icon="download" title={t('MP4')} onPress={askMp4} disabled={off}
          loading={busy?.file === 'clip.mp4'} accessibilityLabel={t('Télécharger le MP4 du clip')} />
        <Button small icon="layers" title={t('HyperFrames')} onPress={() => share('hyperframes.zip')} disabled={off}
          loading={busy?.file === 'hyperframes.zip'}
          accessibilityLabel={t('Projet HyperFrames (HTML + GSAP) à retoucher puis re-rendre avec npx hyperframes render')} />
      </Row>
      {busy ? (
        <Txt size={12} muted>{busy.part == null
          ? t('Téléchargement…')
          : t('Téléchargement… {pct} %', { pct: Math.round(busy.part * 100) })}</Txt>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {ok ? <Msg kind="ok">{ok}</Msg> : null}
    </View>
  )
}
