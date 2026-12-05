// Onglet « Projets » de Clip Maker : projets en cours et finis, actualisés toutes les 3 s tant que l'un d'eux travaille.
import { useCallback, useState } from 'react'
import { StyleSheet, View } from 'react-native'
import { Image } from 'expo-image'
import { useFocusEffect } from 'expo-router'
import { t } from '../../../lib/i18n'
import { Button, Card, Empty, Icon, Msg, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { STEPS, busy, fmtTime, thumbPath, type JobSummary } from '../../../core/clip.ts'
import { STATUS_PILL, listPollActive, publicationParts } from '../../../core/clip-jobs.ts'
import { Pill } from '../../admin/ui'
import type { TabProps } from '../contracts'
import { clipError, listJobs } from '../api'
import { mediaSource, onMediaError, useMediaHeaders } from '../media'
import { usePoll } from '../poll'

export function JobsTab({ onOpenJob }: TabProps) {
  const [items, setItems] = useState<JobSummary[] | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const headers = useMediaHeaders()

  const load = useCallback(() =>
    listJobs()
      .then(r => { setItems(r.items); setErr('') })
      .catch(e => setErr(clipError(e))), [])
  // Un projet supprimé ou lancé depuis une autre page : la liste suit au retour sur l'écran.
  useFocusEffect(useCallback(() => { load() }, [load]))
  // Après une erreur (vérification annulée comprise), plus d'appel automatique : seul « Réessayer » relance, sinon la
  // demande de vérification reviendrait toutes les 3 s.
  usePoll(load, !err && listPollActive(items), 3000)

  const refresh = () => { setRefreshing(true); load().finally(() => setRefreshing(false)) }

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      {err ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{err}</Msg>
          <Button title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} />
        </View>
      ) : null}
      {!items && !err ? <Skeleton h={88} n={4} /> : null}
      {items && !items.length ? (
        <Empty icon="video" title={t('Aucun projet')}>
          {t('Aucun projet pour l’instant : lancez-en un depuis l’onglet « Nouveau ».')}
        </Empty>
      ) : null}
      {items?.map(j => <JobRow key={j.id} job={j} headers={headers} onPress={() => onOpenJob(j.id)} />)}
    </Screen>
  )
}

function JobRow({ job, headers, onPress }: { job: JobSummary; headers: Record<string, string> | null; onPress(): void }) {
  const { c } = useTheme()
  const pill = STATUS_PILL[job.status] ?? { label: job.status, tone: 'muted' as const }
  const step = STEPS.find(([k]) => k === job.step)?.[1]
  const working = busy(job.status)
  const pct = Math.round(Math.max(0, Math.min(1, job.progress || 0)) * 100)
  const title = job.title || t('Sans titre')
  const thumb = job.has_thumb ? (headers ? mediaSource(thumbPath(job.id), headers) : null) : job.thumbnail ? { uri: job.thumbnail } : null
  return (
    <Card onPress={onPress} accessibilityLabel={title} style={{ padding: space.md }}>
      <Row gap={space.md}>
        <View style={{ width: 112, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2,
          alignItems: 'center', justifyContent: 'center' }}>
          {thumb ? (
            <Image source={thumb} style={StyleSheet.absoluteFill} contentFit="cover"
              onError={job.has_thumb ? e => { onMediaError(e.error) } : undefined} />
          ) : <Icon name="video" size={22} color={c.muted} />}
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 6 }}>
          <Txt bold numberOfLines={2}>{title}</Txt>
          <Row gap={6} wrap>
            <Pill tone={pill.tone} dot>{t(pill.label)}</Pill>
            {working && step ? <Txt size={12} muted>{t(step)}</Txt> : null}
            {job.clips > 0 ? <Txt size={12} muted>{t('{done}/{total} clips', { done: job.done, total: job.clips })}</Txt> : null}
            {publicationParts(job.publications).map(x => (
              <Txt key={x.text} size={12} color={x.tone === 'danger' ? c.danger : c.muted}>{t(x.text, x.vars)}</Txt>
            ))}
            {job.duration != null ? <Txt size={12} muted>{fmtTime(job.duration)}</Txt> : null}
          </Row>
          {working ? (
            <View accessibilityRole="progressbar" accessibilityLabel={t('Avancement')} accessibilityValue={{ min: 0, max: 100, now: pct }}
              style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
              <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
            </View>
          ) : null}
        </View>
        <Icon name="right" size={18} color={c.muted} />
      </Row>
    </Card>
  )
}
