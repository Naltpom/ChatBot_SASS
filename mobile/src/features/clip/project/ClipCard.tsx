// Carte d'un clip hors studio : lecture du rendu, note, accroche, raison, légende à copier, fichiers, programmation,
// retouche et suppression.
import * as Clipboard from 'expo-clipboard'
import { useEffect, useRef, useState } from 'react'
import { ActivityIndicator, Pressable, View } from 'react-native'
import { LAYOUT_LABEL, STYLE_LABEL, fmtSize, fmtTime, postText, scoreTone, type Clip, type Job } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { Button, Card, Icon, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { Pill } from '../../admin/ui'
import { ClipFileButtons } from '../parts/ClipFileButtons'
import { ClipPlayer } from '../parts/ClipPlayer'

const PLAYER_W = 220
const COPIED_MS = 1500

export function ClipCard({ job, clip, rank, locked, onEdit, onDelete, onSchedule }: {
  job: Job; clip: Clip; rank: number; locked: boolean; onEdit(): void; onDelete(): void; onSchedule(): void
}) {
  const { c } = useTheme()
  const [copied, setCopied] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])
  const done = clip.status === 'done'
  const len = Math.round(clip.end - clip.start)
  const meta = [
    `${fmtTime(clip.start)} → ${fmtTime(clip.end)}`, t('{n} s', { n: len }), t(STYLE_LABEL[clip.style || 'karaoke']),
    t(LAYOUT_LABEL[clip.layout || 'auto']), clip.size ? fmtSize(clip.size) : '',
  ].filter(Boolean).join(' · ')
  const hasCaption = !!clip.caption || clip.hashtags.length > 0

  const copy = async () => {
    try {
      await Clipboard.setStringAsync(postText(clip.caption || '', clip.hashtags))
      setCopied(true)
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopied(false), COPIED_MS)
    } catch { /* presse-papiers refusé : rien à copier */ }
  }

  return (
    <Card style={{ gap: space.md }}>
      <View style={{ width: PLAYER_W, maxWidth: '100%', alignSelf: 'center' }}>
        {done ? <ClipPlayer jobId={job.id} clip={clip} /> : (
          <View style={{ width: '100%', aspectRatio: 9 / 16, borderRadius: radius.md, backgroundColor: c.surface2, alignItems: 'center',
            justifyContent: 'center', gap: space.sm, padding: space.md }}>
            {clip.status === 'error' ? (
              <>
                <Icon name="info" size={22} color={c.danger} />
                <Txt small center color={c.danger}>{clip.error || t('Rendu raté')}</Txt>
              </>
            ) : (
              <>
                <ActivityIndicator color={c.muted} />
                <Txt small muted>{clip.status === 'running' ? t('Rendu…') : t('En attente')}</Txt>
              </>
            )}
          </View>
        )}
        <View pointerEvents="none" style={{ position: 'absolute', top: space.sm, left: space.sm, paddingHorizontal: 8, paddingVertical: 2,
          borderRadius: 999, backgroundColor: 'rgba(0,0,0,0.6)' }}>
          <Txt size={12} bold color="#fff">#{rank}</Txt>
        </View>
      </View>

      <Row style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <Txt bold numberOfLines={2} style={{ flex: 1 }}>{clip.title || t('Sans titre')}</Txt>
        {clip.score != null ? <Pill tone={scoreTone(clip.score)}>{`${clip.score}/100`}</Pill> : null}
      </Row>
      <Txt size={12} muted>{meta}</Txt>
      {clip.hook ? <Txt small>{`« ${clip.hook} »`}</Txt> : null}
      {clip.reason ? <Txt small muted>{clip.reason}</Txt> : null}

      {hasCaption ? (
        <Pressable onPress={copy} accessibilityRole="button" accessibilityLabel={t('Copier la légende et les hashtags')}
          style={({ pressed }) => ({ gap: 4, padding: space.md, borderRadius: radius.md, backgroundColor: pressed ? c.surface3 : c.surface2 })}>
          {clip.caption ? <Txt small>{clip.caption}</Txt> : null}
          {clip.hashtags.length > 0 ? <Txt small color={c.primary}>{clip.hashtags.join(' ')}</Txt> : null}
          <Row gap={4}>
            <Icon name={copied ? 'check' : 'copy'} size={13} color={copied ? c.ok : c.muted} />
            <Txt size={12} color={copied ? c.ok : c.muted} accessibilityRole="text">{copied ? t('Copié') : t('Copier')}</Txt>
          </Row>
        </Pressable>
      ) : null}

      <ClipFileButtons jobId={job.id} clip={clip} disabled={locked} />
      <Row wrap>
        <Button small icon="calendar" title={t('Programmer')} onPress={onSchedule} disabled={locked || !done} />
        <Button small icon="edit" title={t('Retoucher')} onPress={onEdit} disabled={locked} />
        <Button small kind="danger" icon="trash" title={t('Supprimer')} onPress={onDelete} disabled={locked}
          accessibilityLabel={t('Supprimer le clip')} />
      </Row>
    </Card>
  )
}
