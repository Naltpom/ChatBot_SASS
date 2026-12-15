// Page d'un projet : fiche de la vidéo, avancement, studio (projet à valider ou terminé avec clips) ou courbe et cartes
// des clips, sélection de Claude, coût, et actions du projet (nouvelle sélection, clip à la main, suppression).
import { useRouter } from 'expo-router'
import { useRef, useState, type ReactNode } from 'react'
import { Linking, View, type ScrollViewInstance } from 'react-native'
import { MODEL_LABEL, busy, originLabel, thumbPath, type Clip, type Job, type LaunchSettings } from '../../../../core/apps/clip/jobs/clip.ts'
import { STATUS_PILL, canEdit, isStudio } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { locale, t } from '../../../../lib/i18n'
import { Button, Card, Icon, Msg, Row, Screen, Skeleton, Txt } from '../../../../ui/kit'
import { showDialog } from '../../../../ui/dialog'
import { space, useTheme } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import { clipError, deleteClip, deleteJob, retryJob } from '../../api'
import { mediaSource, useMediaHeaders } from '../media'
import { CostCard } from '../parts/CostCard'
import { Heatmap } from '../parts/Heatmap'
import { SourceCard } from '../parts/SourceCard'
import { ScheduleSheet } from '../schedule/ScheduleSheet'
import { Studio } from '../studio/Studio'
import { AnalyzeSheet } from './AnalyzeSheet'
import { ClipCard } from './ClipCard'
import { EditSheet } from './EditSheet'
import { ManualSheet } from './ManualSheet'
import { StepsCard } from './StepsCard'

type SheetName = 'analyze' | 'manual' | null

export interface ProjectScreenProps {
  job: Job | null; settings: LaunchSettings | null; onJob(j: Job): void; reload(): Promise<void>; error: string
}

export function ProjectScreen({ job, settings, onJob, reload, error }: ProjectScreenProps) {
  const router = useRouter()
  const headers = useMediaHeaders()
  const scroll = useRef<ScrollViewInstance>(null)
  const listY = useRef(0)
  const cardY = useRef(new Map<string, number>())
  const [sheet, setSheet] = useState<SheetName>(null)
  const [edit, setEdit] = useState<Clip | null>(null)
  const [schedule, setSchedule] = useState<Clip | null>(null)
  const [actionErr, setActionErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [retrying, setRetrying] = useState(false)

  const refresh = () => { setRefreshing(true); reload().finally(() => setRefreshing(false)) }

  if (!job) {
    return (
      <Screen onRefresh={error ? refresh : undefined} refreshing={refreshing}>
        {error ? (
          <View style={{ gap: space.sm }}>
            <Msg kind="err">{error}</Msg>
            <Button title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} />
          </View>
        ) : <><Skeleton h={120} /><Skeleton h={300} /></>}
      </Screen>
    )
  }

  const working = busy(job.status)
  const editable = canEdit(job)
  const studio = isStudio(job)

  const act = async (fn: () => Promise<Job>) => {
    setActionErr('')
    try { onJob(await fn()) } catch (e) { setActionErr(clipError(e)) }
  }
  const retry = async () => { setRetrying(true); await act(() => retryJob(job.id)); setRetrying(false) }
  const removeClip = (c: Clip) => showDialog(t('Supprimer le clip'), t('Supprimer le clip « {title} » ?', { title: c.title || t('Sans titre') }), [
    { text: t('Garder'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: () => { act(() => deleteClip(job.id, c.id)) } },
  ])
  const removeJob = () => showDialog(t('Supprimer le projet'), t('Supprimer ce projet, sa vidéo et ses clips ?'), [
    { text: t('Garder'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: async () => {
      setActionErr('')
      try {
        await deleteJob(job.id)
        router.dismissTo('/clip?onglet=projets')
      } catch (e) { setActionErr(clipError(e)) }
    } },
  ])
  const goToClip = (id: string) => {
    const y = cardY.current.get(id)
    if (y != null) scroll.current?.scrollTo({ y: Math.max(0, listY.current + y - space.md), animated: true })
  }

  const head = (
    <SourceCard source={job.source} fileName={job.source.file_name}
      thumb={job.has_thumb && headers ? mediaSource(thumbPath(job.id), headers) : null}
      status={<StatusLine job={job} />} />
  )
  const errors = (
    <>
      {error ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{error}</Msg>
          <Button small title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} style={{ alignSelf: 'flex-start' }} />
        </View>
      ) : null}
      {actionErr ? <Msg kind="err">{actionErr}</Msg> : null}
    </>
  )
  const actions = (
    <Row wrap>
      <Button icon="refresh" title={t('Nouvelle sélection')} disabled={!editable} onPress={() => setSheet('analyze')} />
      {job.status !== 'review'
        ? <Button icon="plus" title={t('Clip à la main')} disabled={!editable} onPress={() => setSheet('manual')} />
        : null}
      <Button kind="danger" icon="trash" title={t('Supprimer le projet')} disabled={working} onPress={removeJob} />
    </Row>
  )
  const sheets = (
    <>
      <AnalyzeSheet visible={sheet === 'analyze'} job={job} settings={settings} onClose={() => setSheet(null)} onJob={onJob} />
      <ManualSheet visible={sheet === 'manual'} job={job} onClose={() => setSheet(null)} onJob={onJob} />
      {edit ? <EditSheet visible job={job} clip={edit} onClose={() => setEdit(null)} onJob={onJob} /> : null}
      {schedule ? <ScheduleSheet visible job={job} clips={[schedule]} onClose={() => setSchedule(null)} onJob={onJob} /> : null}
    </>
  )

  if (studio) {
    return (
      <View style={{ flex: 1 }}>
        <View style={{ paddingHorizontal: space.lg, paddingVertical: space.sm, gap: space.sm, width: '100%', maxWidth: 820, alignSelf: 'center' }}>
          <StatusLine job={job} />
          {errors}
        </View>
        <View style={{ flex: 1 }}>
          <Studio job={job} settings={settings} onJob={onJob} footer={(
            <>
              {head}
              <SelectionCard job={job} />
              <CostCard costs={job.costs} />
              {actions}
            </>
          )} />
        </View>
        {sheets}
      </View>
    )
  }

  const duration = job.source.duration || job.media?.duration || 0
  return (
    <Screen scrollRef={scroll} onRefresh={refresh} refreshing={refreshing}>
      {head}
      {working || job.status === 'error' || job.status === 'interrupted'
        ? <StepsCard job={job} onRetry={retry} retrying={retrying} />
        : null}
      {errors}
      <Heatmap source={job.source} duration={duration} clips={job.clips} onClipPress={goToClip} />
      <SelectionCard job={job} />
      <CostCard costs={job.costs} />
      {job.clips.length > 0 ? (
        <View onLayout={e => { listY.current = e.nativeEvent.layout.y }} style={{ gap: space.md }}>
          <Txt size={18} bold accessibilityRole="header">
            {job.clips.length > 1 ? t('{n} clips', { n: job.clips.length }) : t('{n} clip', { n: job.clips.length })}
          </Txt>
          {job.clips.map((c, i) => (
            <View key={c.id} onLayout={e => { cardY.current.set(c.id, e.nativeEvent.layout.y) }}>
              <ClipCard job={job} clip={c} rank={i + 1} locked={working} onEdit={() => setEdit(c)} onDelete={() => removeClip(c)}
                onSchedule={() => setSchedule(c)} />
            </View>
          ))}
        </View>
      ) : null}
      {actions}
      {sheets}
    </Screen>
  )
}

function StatusLine({ job }: { job: Job }) {
  const { c } = useTheme()
  const pill = STATUS_PILL[job.status] ?? { label: job.status, tone: 'muted' as const }
  const url = job.source.url
  return (
    <Row wrap>
      <Pill tone={pill.tone} dot>{t(pill.label)}</Pill>
      {url ? (
        <Row gap={4}>
          <Txt small color={c.primary} onPress={() => { Linking.openURL(url).catch(() => {}) }}>{t(originLabel(url))}</Txt>
          <Icon name="external" size={13} color={c.primary} />
        </Row>
      ) : null}
    </Row>
  )
}

function Line({ children }: { children: ReactNode }) {
  return <Txt size={12} muted>{children}</Txt>
}

function SelectionCard({ job }: { job: Job }) {
  const a = job.analysis
  if (!a) return null
  const loc = locale()
  const u = job.usage
  const n = job.clips.length
  const usage = u ? {
    model: MODEL_LABEL[u.model] || u.model, input: u.input_tokens.toLocaleString(loc), output: u.output_tokens.toLocaleString(loc),
    cache: u.cache_read.toLocaleString(loc),
  } : null
  return (
    <Card style={{ gap: 6 }}>
      <Row>
        <Icon name="star" size={16} />
        <Txt small bold style={{ flex: 1 }}>{a.by === 'claude' ? t('Sélection de Claude') : t('Sélection automatique (sans IA)')}</Txt>
      </Row>
      {a.summary ? <Txt small>{a.summary}</Txt> : null}
      {usage ? (
        <Line>{u?.cache_read
          ? t('{model} · {input} jetons lus ({cache} en cache), {output} écrits', usage)
          : t('{model} · {input} jetons lus, {output} écrits', usage)}</Line>
      ) : null}
      {job.options.instructions ? <Line>{t('Consigne : « {text} »', { text: job.options.instructions })}</Line> : null}
      {a.auto ? (
        <Line>{n > 1
          ? t('Nombre de clips automatique : {max} au plus pour cette durée, {n} retenus.', { max: a.max_clips ?? '–', n })
          : t('Nombre de clips automatique : {max} au plus pour cette durée, {n} retenu.', { max: a.max_clips ?? '–', n })}</Line>
      ) : null}
    </Card>
  )
}
