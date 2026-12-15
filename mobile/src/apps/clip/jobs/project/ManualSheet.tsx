// « Clip à la main » : deux phrases touchées dans la transcription (la première puis la dernière) font un clip.
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import { fmtTime, type Segment } from '../../../../core/apps/clip/jobs/clip.ts'
import { CLIP_MAX_SEC, CLIP_MIN_SEC, manualClip, rangePick, segInClip, segmentSpan } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { t } from '../../../../lib/i18n'
import { useChangedOrMount } from '../../../../lib/hooks'
import { Button, Field, Msg, Sheet, Skeleton, Txt } from '../../../../ui/kit'
import { List } from '../../../../ui/list'
import { GROUP_HEX, radius, space, useTheme } from '../../../../ui/theme'
import { addClip, clipError, getTranscript } from '../../api'
import type { ProjectSheetProps } from '../contracts'

function SegRow({ seg, on, inClip, onPress }: { seg: Segment; on: boolean; inClip: boolean; onPress(): void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ selected: on }}
      accessibilityHint={inClip ? t('Déjà dans un clip') : undefined}
      style={({ pressed }) => ({ flexDirection: 'row', gap: space.sm, paddingVertical: 8, paddingHorizontal: space.sm, borderRadius: radius.sm,
        borderLeftWidth: 3, borderLeftColor: inClip ? GROUP_HEX.amber : 'transparent',
        backgroundColor: on ? c.infoBg : pressed ? c.surface2 : 'transparent' })}>
      <Txt size={12} muted style={{ width: 52, fontVariant: ['tabular-nums'] }}>{fmtTime(seg.s)}</Txt>
      <Txt small bold={on} style={{ flex: 1 }}>{seg.t}</Txt>
    </Pressable>
  )
}

export function ManualSheet({ visible, job, onClose, onJob }: ProjectSheetProps) {
  const { c } = useTheme()
  const [segs, setSegs] = useState<Segment[] | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [[a, b], setPick] = useState<[number | null, number | null]>([null, null])
  const [title, setTitle] = useState('')
  const [sending, setSending] = useState(false)
  const [err, setErr] = useState('')

  const read = () => { getTranscript(job.id).then(tr => setSegs(tr.segments)).catch(e => setLoadErr(clipError(e))) }
  const load = () => {
    setLoadErr('')
    read()
  }
  const visibleChanged = useChangedOrMount(visible)
  if (visibleChanged && visible) {
    setPick([null, null]); setTitle(''); setErr('')
    if (!segs) setLoadErr('')
  }
  useEffect(() => {
    if (visible && !segs) read()
  }, [visible]) // eslint-disable-line react-hooks/exhaustive-deps -- read et segs lus à l'ouverture : transcription chargée une fois

  const hi = b ?? a
  const span = segs ? segmentSpan(segs, a, hi) : null
  const clip = segs ? manualClip(segs, a, hi, title) : null
  const len = span ? Math.round(span.len) : 0

  const create = async () => {
    if (!clip) return
    setSending(true); setErr('')
    try {
      onJob(await addClip(job.id, clip))
      onClose()
    } catch (e) { setErr(clipError(e)) } finally { setSending(false) }
  }

  return (
    <Sheet visible={visible} title={t('Clip à la main')} onClose={onClose} scroll={false}
      footer={(
        <View style={{ gap: space.sm }}>
          <Field label={t('Titre (facultatif)')} maxLength={120} value={title} onChangeText={setTitle} />
          {err ? <Msg kind="err">{err}</Msg> : null}
          {span && span.len > CLIP_MAX_SEC ? <Txt size={12} color={c.danger}>{t('3 minutes au plus.')}</Txt> : null}
          {span && b != null && span.len < CLIP_MIN_SEC ? <Txt size={12} color={c.danger}>{t('3 secondes au moins.')}</Txt> : null}
          <Button kind="primary" onPress={create} disabled={!clip} loading={sending}
            title={span ? t('Créer le clip ({n} s)', { n: len }) : t('Choisissez les phrases')} />
        </View>
      )}>
      <Txt small muted>{t('Touchez la première phrase, puis la dernière.')}</Txt>
      {loadErr ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{loadErr}</Msg>
          <Button title={t('Réessayer')} icon="refresh" onPress={load} />
        </View>
      ) : null}
      {!segs && !loadErr ? <Skeleton h={240} /> : null}
      {segs ? (
        <List data={segs} extraData={[a, b, job.clips]} keyExtractor={(_, i) => String(i)} contentContainerStyle={{ paddingBottom: space.md }}
          // FlashList pose flex: 1 sur sa vue : flex -1 la garde à la hauteur de ses lignes, rétrécie quand la feuille est pleine.
          style={{ flex: -1 }}
          accessibilityLabel={t('Transcription')} keyboardShouldPersistTaps="handled"
          renderItem={({ item, index }) => (
            <SegRow seg={item} on={a != null && hi != null && index >= a && index <= hi} inClip={segInClip(item, job.clips)}
              onPress={() => setPick(rangePick(a, b, index))} />
          )} />
      ) : null}
    </Sheet>
  )
}
