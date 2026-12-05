// Fiche d'une émission : en-tête, adresse du flux à copier, inscription sur les plateformes, écoutes, épisodes (numéro,
// état, date, durée, taille, erreur). Relue toutes les 5 s tant qu'un son est en préparation et qu'un envoi avance ;
// `episodeId` déroule cet épisode et le fait venir à l'écran. « Modifier » et « Nouvel épisode » seulement si l'émission
// est modifiable (`can_edit`).
import { useRouter } from 'expo-router'
import { useEffect, useRef, useState } from 'react'
import { AppState, Pressable, View, type ScrollViewInstance } from 'react-native'
import {
  EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, categoryLabel, formatDuration, type EpisodeState,
} from '../../core/podcast.ts'
import { getShow, type PodcastEpisode, type ShowWithEpisodes } from './api'
import { CopyFeed } from './CopyFeed'
import { DirectoriesSheet } from './DirectoriesSheet'
import { EpisodeSheet } from './EpisodeSheet'
import { REFRESH_IDLE, REFRESH_MS, episodeNumberLabel, nextRefresh, type RefreshWatch } from './logic.ts'
import { ShowCover } from './ShowCover'
import { ShowSheet } from './ShowSheet'
import { fmtDateTime, fmtSize } from '../../lib/format'
import { getLang, t } from '../../lib/i18n'
import { useLoad } from '../../lib/session'
import { Button, Card, Empty, H2, Icon, Msg, Row, Screen, Skeleton, Txt } from '../../ui/kit'
import { space, useTheme, type Colors } from '../../ui/theme'

type Tone = 'ok' | 'info' | 'muted' | 'err'
const STATE_TONE: Record<EpisodeState, Tone> = {
  published: 'ok', scheduled: 'info', draft: 'muted', receiving: 'info', processing: 'info', error: 'err', deleted: 'muted',
}
const toneColors = (c: Colors, tone: Tone) => ({
  ok: { fg: c.ok, bg: c.okBg }, info: { fg: c.text, bg: c.infoBg }, muted: { fg: c.muted, bg: c.surface2 }, err: { fg: c.danger, bg: c.dangerBg },
}[tone])

/** Relire encore après ces épisodes ? Décidé à chaque nouvelle lecture de l'émission (nextRefresh). */
function useRefreshDecision(episodes: PodcastEpisode[] | null): boolean {
  const watch = useRef<RefreshWatch>(REFRESH_IDLE)
  const [refresh, setRefresh] = useState(false)
  useEffect(() => {
    if (!episodes) return
    watch.current = nextRefresh(watch.current, episodes)
    setRefresh(watch.current.refresh)
  }, [episodes])
  return refresh
}

/** Relit l'émission tant que `active` (app au premier plan seulement, et tout de suite au retour au premier plan). */
function useRefreshWhile(active: boolean, reload: () => void) {
  const latest = useRef(reload)
  useEffect(() => { latest.current = reload })
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => { if (AppState.currentState === 'active') latest.current() }, REFRESH_MS)
    const sub = AppState.addEventListener('change', s => { if (s === 'active') latest.current() })
    return () => { clearInterval(timer); sub.remove() }
  }, [active])
}

function StateChip({ state }: { state: EpisodeState }) {
  const { c } = useTheme()
  const { fg, bg } = toneColors(c, STATE_TONE[state])
  return (
    <View style={{ paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: bg }}>
      <Txt size={12} bold color={fg} numberOfLines={1}>{t(EPISODE_STATE_LABEL[state])}</Txt>
    </View>
  )
}

function ShowHeader({ show }: { show: ShowWithEpisodes }) {
  const categories = show.categories.map(x => categoryLabel(x, getLang())).join(', ')
  return (
    <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
      <ShowCover url={show.image_url} size={80} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt bold size={20} numberOfLines={3} accessibilityRole="header">{show.title}</Txt>
        <Txt small muted numberOfLines={2}>{show.author}</Txt>
        {categories ? <Txt small muted numberOfLines={2}>{categories}</Txt> : null}
      </View>
    </Row>
  )
}

function EpisodeRow({ ep, open, onToggle }: { ep: PodcastEpisode; open: boolean; onToggle: () => void }) {
  const { c } = useTheme()
  const number = episodeNumberLabel(ep)
  const state = t(EPISODE_STATE_LABEL[ep.state])
  return (
    <Card>
      <Pressable onPress={onToggle} accessibilityRole="button" accessibilityState={{ expanded: open }}
        accessibilityLabel={`${number ? `${number} ` : ''}${ep.title}. ${state}`}
        style={({ pressed }) => ({ gap: space.sm, opacity: pressed ? 0.75 : 1 })}>
        {number ? <Txt small muted numberOfLines={1}>{number}</Txt> : null}
        <Txt bold numberOfLines={open ? undefined : 2}>{ep.title}</Txt>
        <Row gap={space.sm} wrap>
          <StateChip state={ep.state} />
          {ep.publish_at ? (
            <Row gap={4}>
              <Icon name="clock" size={14} color={c.muted} />
              <Txt small muted>{fmtDateTime(ep.publish_at)}</Txt>
            </Row>
          ) : null}
          {ep.duration_sec ? <Txt small muted>{formatDuration(ep.duration_sec)}</Txt> : null}
          {ep.audio_size ? <Txt small muted>{fmtSize(ep.audio_size)}</Txt> : null}
          {ep.episode_type !== 'full' ? <Txt small muted>{t(EPISODE_TYPE_LABEL[ep.episode_type])}</Txt> : null}
        </Row>
      </Pressable>
      {ep.state === 'error' && ep.audio_error ? <Msg kind="err">{ep.audio_error}</Msg> : null}
      {open && ep.description ? <Txt small selectable>{ep.description}</Txt> : null}
    </Card>
  )
}

/** Fait défiler l'écran jusqu'à l'épisode `target` une fois sa place connue (une seule fois). */
function useScrollToEpisode(target: number | null) {
  const scrollRef = useRef<ScrollViewInstance>(null)
  const listY = useRef<number | null>(null)
  const rows = useRef(new Map<number, number>())
  const done = useRef(false)
  const attempt = () => {
    const y = target == null ? undefined : rows.current.get(target)
    if (done.current || listY.current == null || y == null) return
    done.current = true
    scrollRef.current?.scrollTo({ y: Math.max(0, listY.current + y - space.xl), animated: true })
  }
  return {
    scrollRef,
    onListLayout: (y: number) => { listY.current = y; attempt() },
    onRowLayout: (id: number, y: number) => { rows.current.set(id, y); if (id === target) attempt() },
  }
}

function ShowBody({ id, episodeId }: { id: number; episodeId: number | null }) {
  const router = useRouter()
  const data = useLoad(() => getShow(id), [id], 'podcasts.show')
  const [openId, setOpenId] = useState<number | null>(episodeId)
  const [pulling, setPulling] = useState(false)
  const [sheet, setSheet] = useState<null | 'edit' | 'add' | 'directories'>(null)
  const [note, setNote] = useState('')
  useEffect(() => { if (!data.loading) setPulling(false) }, [data.loading])
  const show = data.data
  const canEdit = !!show?.can_edit
  const done = (msg: string) => { setSheet(null); setNote(msg); data.reload() }
  const episodes = show?.episodes || []
  useRefreshWhile(useRefreshDecision(show?.episodes ?? null), data.reload)
  const scroll = useScrollToEpisode(episodeId)
  const refresh = () => { setPulling(true); data.reload() }
  return (
    <Screen onRefresh={refresh} refreshing={pulling} scrollRef={scroll.scrollRef}>
      {data.error ? <Msg kind="err">{data.error}</Msg> : null}
      {!show && !data.error ? <Skeleton h={120} n={2} /> : null}
      {show ? (
        <>
          <ShowHeader show={show} />
          <CopyFeed show={show} />
          <Row gap={space.sm} wrap>
            <Button small icon="link" title={t('Inscrire mon podcast')} onPress={() => setSheet('directories')} />
            <Button small icon="chart" title={t('Écoutes')} onPress={() => router.push('/podcasts/stats')} />
            {canEdit ? <Button small icon="edit" title={t('Modifier')} onPress={() => setSheet('edit')} /> : null}
          </Row>
          {note ? <Msg kind="ok">{note}</Msg> : null}
          {!show.image_url && show.can_edit ? <Msg kind="info">{t('Ajoutez l’image de l’émission (Modifier) : Apple et Spotify la demandent.')}</Msg> : null}
          <Row gap={space.sm}>
            <View style={{ flex: 1, minWidth: 0 }}><H2>{t('Épisodes ({n})', { n: episodes.length })}</H2></View>
            {canEdit ? <Button small kind="primary" icon="plus" title={t('Nouvel épisode')} onPress={() => setSheet('add')} /> : null}
          </Row>
          {episodes.length === 0 ? (
            <Empty title={t('Aucun épisode')} icon="mic">
              {t('Ajoutez un fichier son, ou le son d’une vidéo de la bibliothèque, et choisissez son heure de sortie.')}
            </Empty>
          ) : (
            <View style={{ gap: space.md }} onLayout={e => scroll.onListLayout(e.nativeEvent.layout.y)}>
              {episodes.map(ep => (
                <View key={ep.id} onLayout={e => scroll.onRowLayout(ep.id, e.nativeEvent.layout.y)}>
                  <EpisodeRow ep={ep} open={openId === ep.id} onToggle={() => setOpenId(o => (o === ep.id ? null : ep.id))} />
                </View>
              ))}
            </View>
          )}
          {sheet === 'directories' ? (
            <DirectoriesSheet show={show} canEdit={canEdit} onClose={() => setSheet(null)} onSaved={() => data.reload()} />
          ) : null}
          {sheet === 'edit' ? <ShowSheet show={show} onClose={() => setSheet(null)} onDone={() => done(t('Émission enregistrée.'))} /> : null}
          {sheet === 'add' ? (
            <EpisodeSheet show={show} onDone={done} onClose={changed => { setSheet(null); if (changed) data.reload() }} />
          ) : null}
        </>
      ) : null}
    </Screen>
  )
}

export function ShowScreen({ id, episodeId }: { id: number | null; episodeId: number | null }) {
  if (id == null) return <Screen><Msg kind="err">{t('Émission introuvable.')}</Msg></Screen>
  return <ShowBody id={id} episodeId={episodeId} />
}
