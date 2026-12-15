// Un projet de la liste : vignette avec le logo de son origine, statut et étape, titre, date relative, origine et
// durée, la raison d'une erreur ou le détail du travail, ses publications, l'avancement pendant le travail, et un geste
// direct (relancer, valider les moments, supprimer après confirmation) avec les mêmes appels que la page du projet.
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { Image } from 'expo-image'
import { t } from '../../../../lib/i18n'
import { showDialog } from '../../../../ui/dialog'
import { Button, Card, Icon, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { STEPS, fmtTime, thumbPath, type JobSummary } from '../../../../core/apps/clip/jobs/clip.ts'
import { STATUS_PILL, publicationParts } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { JOB_ACTION_LABEL, JOB_ORIGIN_LABEL, jobActions, jobDetail, jobOrigin, jobShowsProgress, type JobAction } from '../../../../core/apps/clip/jobs/clip-home.ts'
import { Pill } from '../../../../ui/pill'
import { clipError, deleteJob, retryJob } from '../../api'
import { mediaSource, onMediaError } from '../media'
import { agoPhrase } from '../parts/home-texts'
import { SourceLogo } from '../parts/SourceLogo'

export function JobCard({ job, headers, now, onOpen, onChanged }: {
  job: JobSummary; headers: Record<string, string> | null; now: number; onOpen(): void; onChanged(): void
}) {
  const { c } = useTheme()
  const [acting, setActing] = useState(false)
  const [actionErr, setActionErr] = useState('')
  const pill = STATUS_PILL[job.status] ?? { label: job.status, tone: 'muted' as const }
  const step = job.status === 'running' ? STEPS.find(([k]) => k === job.step)?.[1] : null
  const origin = jobOrigin(job)
  const detail = jobDetail(job)
  const when = agoPhrase(job.created_at * 1000, now)
  const meta = [t(when.text, when.vars), t(JOB_ORIGIN_LABEL[origin]), ...(job.duration != null ? [fmtTime(job.duration)] : [])].join(' · ')
  const title = job.title || t('Sans titre')
  const pct = Math.round(Math.max(0, Math.min(1, job.progress || 0)) * 100)
  const thumb = job.has_thumb ? (headers ? mediaSource(thumbPath(job.id), headers) : null) : job.thumbnail ? { uri: job.thumbnail } : null

  const act = async (fn: () => Promise<unknown>) => {
    setActing(true); setActionErr('')
    try { await fn(); onChanged() } catch (e) { setActionErr(clipError(e)) } finally { setActing(false) }
  }
  const remove = () => showDialog(t('Supprimer le projet'), t('Supprimer ce projet, sa vidéo et ses clips ?'), [
    { text: t('Garder'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: () => { act(() => deleteJob(job.id)) } },
  ])
  const run = (a: JobAction) => (a === 'review' ? onOpen() : a === 'retry' ? act(() => retryJob(job.id)) : remove())

  return (
    <Card style={{ padding: space.md, gap: space.md }}>
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`${title}, ${t(pill.label)}`}
        style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, opacity: pressed ? 0.7 : 1 })}>
        <View style={{ width: 112, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2,
          alignItems: 'center', justifyContent: 'center' }}>
          {thumb ? (
            <Image source={thumb} style={StyleSheet.absoluteFill} contentFit="cover"
              onError={job.has_thumb ? e => { onMediaError(e.error) } : undefined} />
          ) : <Icon name="video" size={22} color={c.muted} />}
          <View accessibilityLabel={t(JOB_ORIGIN_LABEL[origin])}
            style={{ position: 'absolute', left: 4, bottom: 4, padding: 3, borderRadius: 6, backgroundColor: c.surface }}>
            <SourceLogo source={origin} size={14} />
          </View>
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
          <Row gap={6}>
            <Pill tone={pill.tone} dot>{t(pill.label)}</Pill>
            {step ? <Txt size={12} muted numberOfLines={1} style={{ flexShrink: 1 }}>{t(step)}</Txt> : null}
          </Row>
          <Txt bold numberOfLines={2}>{title}</Txt>
          <Txt size={12} muted numberOfLines={1}>{meta}</Txt>
        </View>
        <Icon name="right" size={18} color={c.muted} />
      </Pressable>
      {detail ? (
        <Txt small color={detail.tone === 'danger' ? c.danger : c.muted}>
          {t(detail.text, { ...detail.vars, step: t(String(detail.vars.step ?? '')) })}
        </Txt>
      ) : null}
      {publicationParts(job.publications).length ? (
        <Row gap={6} wrap>
          {publicationParts(job.publications).map(x => (
            <Txt key={x.text} size={12} color={x.tone === 'danger' ? c.danger : c.muted}>{t(x.text, x.vars)}</Txt>
          ))}
        </Row>
      ) : null}
      {jobShowsProgress(job) ? (
        <View accessibilityRole="progressbar" accessibilityLabel={t('Avancement')} accessibilityValue={{ min: 0, max: 100, now: pct }}
          style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
          <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
        </View>
      ) : null}
      <JobActions actions={jobActions(job)} acting={acting} onAction={run} />
      {actionErr ? <Txt small color={c.danger} accessibilityRole="text">{actionErr}</Txt> : null}
    </Card>
  )
}

const ACTION_ICON = { retry: 'refresh', review: 'check', delete: 'trash' } as const

function JobActions({ actions, acting, onAction }: { actions: JobAction[]; acting: boolean; onAction(a: JobAction): void }) {
  if (!actions.length) return null
  return (
    <Row gap={space.sm} wrap>
      {actions.map(a => (
        <Button key={a} icon={ACTION_ICON[a]} title={t(JOB_ACTION_LABEL[a])} disabled={acting && a !== 'review'}
          kind={a === 'review' ? 'primary' : a === 'delete' ? 'danger' : 'secondary'} onPress={() => onAction(a)} />
      ))}
    </Row>
  )
}
