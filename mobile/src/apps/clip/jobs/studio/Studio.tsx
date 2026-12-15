// Studio d'un projet « À valider » (ou terminé, en lecture) : un clip à la fois. Bande des clips, aperçu 9:16 (balayer à
// gauche ou à droite pour changer de clip), lecture du moment, notes, relecture par l'IA, miniature et programmation
// automatique, actions, puis les onglets Montage, Moment, Texte (avec les textes par plateforme de l'IA) et Analyse (avec
// les réglages choisis par l'IA). Tout s'enregistre seul ; un clip validé se crée sur le serveur pendant qu'on passe aux
// suivants. Clip créé, onglet Montage : la vidéo d'origine, muette, suit le MP4 sous son lecteur.
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { Pressable, ScrollView, View } from 'react-native'
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler'
import { costUsd, fmtTime, fmtUsd, type Candidate, type Clip, type Job, type Platform9x16, type Word } from '../../../../core/apps/clip/jobs/clip.ts'
import { CLIP_STATE, DEFAULT_PLACEMENT, LOCKED, clampBounds, newMoment, nextClipId, nextDraft, payload } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { t } from '../../../../lib/i18n'
import { useChangedOrMount } from '../../../../lib/hooks'
import { Button, Empty, Msg, Row, Seg, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import type {
  MontageProps, MontageTool, Placement, PreviewFrame, PreviewHandle, PreviewMode, StudioProps, StudioTabProps,
} from '../contracts'
import { clipError, clipMontage, getWords } from '../../api'
import { loadPref, savePref } from '../prefs'
import { ClipPlayer } from '../parts/ClipPlayer'
import { AiClipStatus } from '../project/ClipCard'
import { Slider } from '../parts/Slider'
import { Preview } from '../preview/Preview'
import { AiSheet } from '../montage/AiSheet'
import { MontageOverlay } from '../montage/MontageOverlay'
import { MontageTab } from '../montage/MontageTab'
import { MomentTab } from '../moment/MomentTab'
import { ScheduleSheet } from '../schedule/ScheduleSheet'
import { ActionBar } from './ActionBar'
import { AnalysisTab } from './AnalysisTab'
import { ClipStrip } from './ClipStrip'
import { ScoreStrip } from './ScoreStrip'
import { TextTab } from './TextTab'
import { useDrafts } from './useDrafts'
import { useFollowedTime, useSourceFollow, type SourceFollow } from './useSourceFollow'

/** Vidéo d'origine, muette, sous le lecteur du MP4 : seule à se redessiner quand l'instant suivi change, car sur le
 *  web le lecteur du MP4 recharge sa vidéo au premier rendu qui suit son chargement. */
function FollowedSource({ follow, view, montage, placement, safe }: {
  follow: SourceFollow; view: RefObject<PreviewHandle | null>; montage: MontageProps; placement: Placement; safe: Platform9x16[]
}) {
  const time = useFollowedTime(follow.follower, montage.clip)
  return (
    <View style={{ gap: 4 }}>
      <Preview ref={view} jobId={montage.job.id} clip={montage.clip} duration={montage.duration} ratio={montage.ratio} words={montage.words}
        mode="source" muted placement={placement} safe={safe} onTime={follow.onSourceTime}
        overlay={(frame: PreviewFrame) => <MontageOverlay {...montage} mode="source" t={time} frame={frame} />} />
      <Txt size={12} muted>{t('Temps de la source : {time}', { time: fmtTime(time, true) })}</Txt>
    </View>
  )
}

type Tab = 'montage' | 'moment' | 'texte' | 'analyse'
const TABS: [Tab, string][] = [['montage', 'Montage'], ['moment', 'Moment'], ['texte', 'Texte'], ['analyse', 'Analyse']]
const SWIPE_PX = 60
const NEXT_DRAFT_MS = 350

const parseSafe = (raw: string | null): Platform9x16[] => {
  try {
    const v = JSON.parse(raw || '')
    return Array.isArray(v) ? v.filter((x): x is Platform9x16 => x === 'tiktok' || x === 'reels' || x === 'shorts') : ['tiktok']
  } catch { return ['tiktok'] }
}

export function Studio({ job, settings, onJob, footer }: StudioProps) {
  const { c } = useTheme()
  const drafts = useDrafts(job, onJob)
  const { clips } = drafts
  const readOnly = job.status !== 'review'
  const duration = job.source.duration || job.media?.duration || 0
  const ratio = job.media ? job.media.width / job.media.height : 16 / 9
  const preview = useRef<PreviewHandle>(null)
  const sourceView = useRef<PreviewHandle>(null)

  const [sel, setSel] = useState<string | null>(() => (job.clips.find(x => x.status === 'draft') || job.clips[0])?.id ?? null)
  const [tab, setTab] = useState<Tab>('montage')
  const [mode, setModeRaw] = useState<PreviewMode>('clip')
  const [layer, setLayer] = useState<string | null>(null)
  const [tool, setTool] = useState<MontageTool>('none')
  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [note, setNote] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [words, setWords] = useState<Word[]>([])
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [fps, setFps] = useState<number | null>(null)
  const [showFps, setShowFps] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [showRender, setShowRender] = useState(true)
  const [safe, setSafeRaw] = useState<Platform9x16[]>(['tiktok'])
  const [ai, setAi] = useState<{ busy: boolean; note: string | null } | null>(null)
  const [schedule, setSchedule] = useState<Clip[] | null>(null)
  const [derushKeys, setDerushKeys] = useState<Record<string, string>>({})

  useEffect(() => { getWords(job.id).then(r => setWords(r.words)).catch(() => {}) }, [job.id])
  useEffect(() => { loadPref('clip.safe', parseSafe).then(setSafeRaw) }, [])
  const setSafe = (s: Platform9x16[]) => { setSafeRaw(s); savePref('clip.safe', s) }

  const idx = Math.max(0, clips.findIndex(x => x.id === sel))
  const clip = clips[idx] || null
  const locked = !!clip && LOCKED.has(clip.status)
  const editable = !readOnly && !!clip && !locked
  const rendered = clip?.status === 'done' && showRender && mode === 'clip'
  const follow = useSourceFollow(sourceView, clip, rendered && tab === 'montage')

  const selChanged = useChangedOrMount(sel)
  if (selChanged) {
    setModeRaw('clip'); setTool('none'); setCandidates([]); setShowRender(true)
    const ls = clip?.composition?.layers || []
    setLayer(ls.at(-1)?.id || null)
  }

  const seek = useCallback((at: number) => {
    const v = Math.max(0, Math.min(at, duration || at))
    preview.current?.seek(v)
    setTime(v)
  }, [duration])
  const go = useCallback((i: number) => {
    const list = drafts.current()
    const next = list[((i % list.length) + list.length) % Math.max(list.length, 1)]
    if (!next) return
    setSel(next.id); setNote(null); setErr('')
    preview.current?.pause()
    sourceView.current?.pause()
    preview.current?.seek(next.start)
    setTime(next.start)
  }, [drafts])
  const select = useCallback((id: string) => go(drafts.current().findIndex(x => x.id === id)), [go, drafts])

  const setMode = (m: PreviewMode) => { setModeRaw(m); if (m === 'source') setShowRender(false) }
  const update = (patch: Partial<Clip>) => { if (clip && editable) drafts.update(clip.id, patch) }

  const add = () => {
    const list = drafts.current()
    const m = newMoment(time, duration, words, job.options, nextClipId(list))
    drafts.add(m); setSel(m.id); setTab('moment')
  }
  const remove = () => {
    if (!clip) return
    const next = clips[idx + 1] || clips[idx - 1]
    drafts.remove(clip.id); setSel(next?.id || null)
  }
  const onValidated = (j: Job) => {
    if (!clip) return
    const n = nextDraft(j.clips.findIndex(x => x.id === clip.id), j.clips)
    const nextId = n >= 0 ? j.clips[n].id : null
    setNote(nextId ? t('Clip validé : il se crée pendant que vous passez au suivant.') : t('Clip validé : il se crée. C’était le dernier à valider.'))
    if (nextId) setTimeout(() => select(nextId), NEXT_DRAFT_MS)
  }
  const askAi = async (instructions: string) => {
    if (!clip) return
    const id = clip.id
    setErr(''); setNote(null)
    await drafts.flush()
    const r = await clipMontage(job.id, id, instructions)
    drafts.update(id, { composition: r.composition, layout: 'compose' })
    setLayer(r.composition.layers[0]?.id || null); setTab('montage'); setModeRaw('clip'); setShowRender(false)
    const reason = r.composition.reason || t('Montage proposé.')
    const usd = costUsd(r.cost)
    setNote(usd == null ? reason : `${reason} · ${fmtUsd(usd)}`)
  }
  const submitAi = async (instructions: string) => {
    setAi({ busy: true, note: null })
    try { await askAi(instructions); setAi(null) } catch (e) { setAi({ busy: false, note: clipError(e) }) }
  }
  const togglePlay = () => {
    if (!clip) return
    if (playing) { preview.current?.pause(); return }
    if (time < clip.start - 0.05 || time >= clip.end - 0.1) seek(clip.start)
    preview.current?.play()
  }

  const editingFrame = mode === 'source' || tool !== 'none' || (tab === 'montage' && clip?.layout === 'compose' && !!layer && editable)
  const swipe = usePanGesture({
    enabled: !dragging && !editingFrame && clips.length > 1, runOnJS: true, activeOffsetX: [-20, 20], failOffsetY: [-20, 20],
    onDeactivate: e => {
      if (e.canceled) return
      if (Math.abs(e.translationX) > SWIPE_PX && Math.abs(e.translationX) > Math.abs(e.translationY) * 1.5) go(idx + (e.translationX < 0 ? 1 : -1))
    },
  })

  if (!clip) {
    return (
      <View style={{ gap: space.md }}>
        <Empty icon="video" title={t('Aucun clip dans ce projet.')}
          action={!readOnly ? <Button kind="primary" icon="plus" title={t('Ajouter un moment')} onPress={add} /> : undefined} />
        {footer}
      </View>
    )
  }

  const tabProps: StudioTabProps = {
    job, clip, clips, duration, ratio, words, t: time, readOnly, locked, settings,
    update, setBounds: (s, e) => { const [a, b] = clampBounds(s, e, duration); update({ start: a, end: b }) },
    seek, select, flush: drafts.flush, onJob, askAi, setDragging,
  }
  const montage: MontageProps = {
    ...tabProps, mode, setMode, layer, setLayer, openAi: () => setAi({ busy: false, note: null }),
    tool, setTool, candidates, setCandidates, note, setNote, rendered,
  }
  const placement = {
    sub_bottom: clip.sub_bottom ?? settings?.sub_bottom ?? DEFAULT_PLACEMENT.sub_bottom,
    sub_side: settings?.sub_side ?? DEFAULT_PLACEMENT.sub_side,
    hook_top: clip.hook_top ?? settings?.hook_top ?? DEFAULT_PLACEMENT.hook_top,
  }
  // Relecture, textes, miniature et programmation arrivent après le rendu : lus sur le clip du serveur, jamais sur le brouillon.
  const srv = job.clips.find(x => x.id === clip.id)
  const state = CLIP_STATE[clip.status] ?? { label: clip.status, tone: 'muted' as const }
  const draftCount = clips.filter(x => x.status === 'draft').length
  const error = err || drafts.error

  return (
    <View style={{ flex: 1 }}>
      <ScrollView scrollEnabled={!dragging} keyboardShouldPersistTaps="handled" contentInsetAdjustmentBehavior="automatic"
        contentContainerStyle={{ padding: space.lg, paddingBottom: 48, gap: space.md, width: '100%', maxWidth: 820, alignSelf: 'center' }}>
        <ClipStrip clips={clips} index={idx} readOnly={readOnly} t={time} save={drafts.status}
          onGo={go} onAdd={add} onSchedule={() => setSchedule(clips)} />
        {error ? <Msg kind="err">{error}</Msg> : null}
        {note ? <Msg kind="ok">{note}</Msg> : null}

        <Row style={{ alignItems: 'flex-start' }}>
          <Pill tone={state.tone} dot>{t(state.label)}</Pill>
          <Txt bold numberOfLines={2} style={{ flex: 1 }}>{clip.title || t('Moment')}</Txt>
        </Row>
        <GestureDetector gesture={swipe}>
          <View style={{ width: '100%', maxWidth: mode === 'source' ? undefined : 340, alignSelf: 'center' }}>
            {rendered
              ? <ClipPlayer key={`${clip.id}-${clip.rendered_at ?? ''}`} jobId={job.id} clip={clip} onTime={follow.onClipTime} />
              : <Preview ref={preview} jobId={job.id} clip={clip} duration={duration} ratio={ratio} words={words} mode={mode}
                  placement={placement} safe={safe} onFps={setFps}
                  onTime={(at: number, on: boolean) => { setTime(at); setPlaying(on) }}
                  overlay={tab === 'montage' ? (frame: PreviewFrame) => <MontageOverlay {...montage} frame={frame} /> : undefined} />}
          </View>
        </GestureDetector>
        {rendered && tab === 'montage' ? (
          <FollowedSource follow={follow} view={sourceView} montage={montage} placement={placement} safe={safe} />
        ) : null}
        {!rendered ? (
          <View style={{ gap: 4 }}>
            <Row>
              <Button small kind="primary" icon={playing ? 'close' : 'video'} onPress={togglePlay}
                accessibilityLabel={playing ? t('Pause') : t('Lire le moment')} />
              <View style={{ flex: 1 }}>
                <Slider label={t('Position dans le moment')} min={clip.start} max={clip.end} step={0.05}
                  value={Math.min(Math.max(time, clip.start), clip.end)} onChange={seek} />
              </View>
              <Pressable onLongPress={() => setShowFps(v => !v)} accessibilityRole="text"
                accessibilityHint={t('Appui long : images par seconde de l’aperçu')}>
                <Txt size={12} muted>{`${fmtTime(Math.max(0, time - clip.start), true)} / ${fmtTime(clip.end - clip.start, true)}`}</Txt>
              </Pressable>
            </Row>
            {showFps ? <Txt size={12} muted>{fps == null ? t('— img/s') : t('{n} img/s', { n: Math.round(fps) })}</Txt> : null}
          </View>
        ) : null}
        {clip.status === 'done' ? (
          <Seg label={t('Vue')} value={rendered ? 'rendu' : 'apercu'} onChange={v => { setShowRender(v === 'rendu'); if (v === 'rendu') setModeRaw('clip') }}
            options={[['rendu', t('Clip créé')], ['apercu', t('Aperçu')]]} />
        ) : null}
        <ScoreStrip clip={clip} onOpen={() => setTab('analyse')} />
        {srv ? <AiClipStatus jobId={job.id} clip={srv} /> : null}
        <ActionBar job={job} clip={clip} readOnly={readOnly} locked={locked} draftCount={draftCount}
          payloads={() => drafts.current().map(payload)} onJob={onJob} onValidated={onValidated}
          onReopened={() => setShowRender(false)} onRemove={remove} onAi={montage.openAi}
          onSchedule={() => setSchedule([clip])} onError={setErr} />

        <View style={{ height: 1, backgroundColor: c.border, marginVertical: space.xs }} />
        <Seg<Tab> label={t('Réglages du clip')} value={tab} onChange={setTab} options={TABS.map(([k, l]) => [k, t(l)])} />
        {locked ? <Msg kind="info">{t('Clip validé : il se crée. Il redevient modifiable une fois créé.')}</Msg> : null}
        {readOnly ? <Msg kind="info">{t('Projet terminé : « Modifier » rouvre le studio pour retoucher un clip.')}</Msg> : null}
        {tab === 'montage' ? <MontageTab {...montage} /> : null}
        {tab === 'moment' ? <MomentTab {...tabProps} computed={derushKeys} setComputed={(id, key) => setDerushKeys(m => ({ ...m, [id]: key }))} /> : null}
        {tab === 'texte' ? <TextTab key={clip.id} {...tabProps} safe={safe} setSafe={setSafe} editAll={drafts.edit} texts={srv?.texts} /> : null}
        {tab === 'analyse' ? <AnalysisTab clip={clip} aiSettings={srv?.ai_settings} /> : null}
        {footer ? <View style={{ height: 1, backgroundColor: c.border, marginVertical: space.xs }} /> : null}
        {footer}
      </ScrollView>

      <AiSheet visible={!!ai} busy={!!ai?.busy} note={ai?.note} onClose={() => { if (!ai?.busy) setAi(null) }} onSubmit={submitAi} />
      {schedule ? <ScheduleSheet visible job={job} clips={schedule} onClose={() => setSchedule(null)} onJob={onJob} /> : null}
    </View>
  )
}
