// Modifier un épisode du flux (textes, numéros, type) ou le retirer du flux. Un épisode retiré garde son identifiant
// réservé : les applis d'écoute ne le confondent jamais avec un nouveau.
import { useState } from 'react'
import { View } from 'react-native'
import { removeEpisode, updateEpisode, type PodcastEpisode } from './api'
import { EpisodeForm } from './EpisodeForm'
import { episodeEdit, episodeEditBody, type EpisodeEdit } from './logic.ts'
import { t } from '../../../../lib/i18n'
import { showDialog } from '../../../../ui/dialog'
import { Button, Msg, Row, Sheet, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'

export function EpisodeSheet({ episode, onClose, onDone }:
  { episode: PodcastEpisode; onClose: () => void; onDone: (msg: string) => void }) {
  const [draft, setDraft] = useState<EpisodeEdit>(() => episodeEdit(episode))
  const set = (patch: Partial<EpisodeEdit>) => setDraft(d => ({ ...d, ...patch }))
  const [busy, setBusy] = useState<'save' | 'remove' | null>(null)
  const [err, setErr] = useState('')

  const save = async () => {
    const r = episodeEditBody(draft)
    if (r.error !== undefined) { setErr(t(r.error)); return }
    setBusy('save'); setErr('')
    try { await updateEpisode(episode.id, r.body); onDone(t('Épisode enregistré.')) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  const remove = () => showDialog(t('Retirer « {title} » du flux ?', { title: episode.title }),
    t('Les applis d’écoute le retirent à leur prochaine lecture du flux. La publication d’où il vient ne change pas.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Retirer du flux'), style: 'destructive', onPress: async () => {
        setBusy('remove'); setErr('')
        try { await removeEpisode(episode.id); onDone(t('Épisode retiré du flux.')) }
        catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
      } },
    ])

  const footer = (
    <View style={{ gap: space.sm }}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Row gap={space.sm}>
        <Button flex kind="ghost" title={t('Annuler')} onPress={onClose} disabled={busy != null} />
        <Button flex kind="primary" title={busy === 'save' ? t('Enregistrement…') : t('Enregistrer')} loading={busy === 'save'}
          disabled={busy === 'remove'} onPress={save} />
      </Row>
    </View>
  )
  return (
    <Sheet visible title={t('Modifier l’épisode')} onClose={onClose} footer={footer}>
      <EpisodeForm value={draft} set={set} />
      <View style={{ gap: space.sm, marginTop: space.md }}>
        <Button kind="danger" icon="trash" title={t('Retirer du flux…')} loading={busy === 'remove'} disabled={busy === 'save'} onPress={remove} />
        <Txt small muted>{t('Le son reste celui de la publication ; pour en changer, publiez un nouvel épisode.')}</Txt>
      </View>
    </Sheet>
  )
}
