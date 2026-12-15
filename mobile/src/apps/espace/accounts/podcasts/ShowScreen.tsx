// Réglages d'une émission, dans la fiche de son compte (Mes réseaux) : en-tête, adresse du flux à copier, inscription
// sur les plateformes, aperçu du flux, écoutes, épisodes (numéro, état, date, durée, taille, erreur). Les réglages de
// l'émission sont au propriétaire du compte (`manage`) ; les épisodes se modifient et se retirent dès que l'émission
// est modifiable (`can_edit`). Un épisode naît d'une publication : pas de création ici. Relue toutes les 5 s tant
// qu'un son est en préparation et qu'il avance.
import { useRouter } from 'expo-router'
import { useEffect, useRef, useState } from 'react'
import { AppState, Pressable, View } from 'react-native'
import { categoryLabel, formatDuration } from '../../../../core/apps/content/composer/podcast.ts'
import { getShow, type PodcastEpisode, type ShowWithEpisodes } from './api'
import { CopyFeed } from './CopyFeed'
import { DirectoriesSheet } from './DirectoriesSheet'
import { EpisodeSheet } from './EpisodeSheet'
import { FeedSheet } from './FeedSheet'
import {
  REFRESH_IDLE, REFRESH_MS, episodeNumberLabel, episodePostId, episodeStateLabel, episodeStateTone, episodeTypeLabel, nextRefresh,
  showRights, type RefreshWatch, type Tone,
} from './logic.ts'
import { ShowListens } from './ShowListens'
import { ShowCover } from './ShowCover'
import { ShowSheet } from './ShowSheet'
import { fmtDateTime, fmtSize } from '../../../../lib/format'
import { getLang, t } from '../../../../lib/i18n'
import { useLoad } from '../../../../lib/session'
import { Button, Card, Empty, H2, Icon, Msg, Row, Skeleton, Txt } from '../../../../ui/kit'
import { space, useTheme, type Colors } from '../../../../ui/theme'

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

function StateChip({ state }: { state: string }) {
  const { c } = useTheme()
  const { fg, bg } = toneColors(c, episodeStateTone(state))
  return (
    <View style={{ paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: bg }}>
      <Txt size={12} bold color={fg} numberOfLines={1}>{t(episodeStateLabel(state))}</Txt>
    </View>
  )
}

function ShowHeader({ show }: { show: ShowWithEpisodes }) {
  const categories = show.categories.map(x => categoryLabel(x, getLang())).join(', ')
  return (
    <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
      <ShowCover url={show.image_url} size={80} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt bold size={18} numberOfLines={3}>{show.title}</Txt>
        <Txt small muted numberOfLines={2}>{show.author}</Txt>
        {categories ? <Txt small muted numberOfLines={2}>{categories}</Txt> : null}
      </View>
    </Row>
  )
}

function EpisodeRow({ ep, open, canEdit, onToggle, onEdit }: {
  ep: PodcastEpisode; open: boolean; canEdit: boolean; onToggle: () => void; onEdit: () => void
}) {
  const { c } = useTheme()
  const router = useRouter()
  const number = episodeNumberLabel(ep)
  const state = t(episodeStateLabel(ep.state))
  const post = episodePostId(ep)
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
          {ep.episode_type !== 'full' ? <Txt small muted>{t(episodeTypeLabel(ep.episode_type))}</Txt> : null}
        </Row>
      </Pressable>
      {ep.state === 'error' && ep.audio_error ? <Msg kind="err">{ep.audio_error}</Msg> : null}
      {open && ep.description ? <Txt small selectable>{ep.description}</Txt> : null}
      {open && (canEdit || post != null) ? (
        <Row gap={space.sm} wrap>
          {canEdit ? <Button small icon="edit" title={t('Modifier')} onPress={onEdit} /> : null}
          {post != null ? <Button small kind="ghost" title={t('Voir la publication')}
            onPress={() => router.push({ pathname: '/post/[id]', params: { id: String(post) } })} /> : null}
        </Row>
      ) : null}
    </Card>
  )
}

/** Réglages de l'émission `id` ; `manage` : la personne est propriétaire du compte. `onChanged` relit la fiche
 *  (nom et image du compte suivent ceux de l'émission). */
export function ShowSettings({ id, manage, onChanged }: { id: number; manage: boolean; onChanged: () => void }) {
  const router = useRouter()
  const data = useLoad(() => getShow(id), [id], 'podcasts.show')
  const [openId, setOpenId] = useState<number | null>(null)
  const [sheet, setSheet] = useState<null | 'edit' | 'directories' | 'feed'>(null)
  const [editing, setEditing] = useState<PodcastEpisode | null>(null)
  const [note, setNote] = useState('')
  const show = data.data
  const rights = showRights(manage, show ?? null)
  const episodes = show?.episodes || []
  useRefreshWhile(useRefreshDecision(show?.episodes ?? null), data.reload)
  const done = (msg: string) => { setSheet(null); setEditing(null); setNote(msg); data.reload() }

  if (data.error && !show) return <Msg kind="err">{data.error}</Msg>
  if (!show) return <Skeleton h={120} n={2} />
  return (
    <>
      <Card>
        <ShowHeader show={show} />
        <CopyFeed show={show} />
        <Row gap={space.sm} wrap>
          <Button small icon="link" title={t('Inscrire sur les plateformes')} onPress={() => setSheet('directories')} />
          <Button small icon="eye" title={t('Aperçu du flux')} onPress={() => setSheet('feed')} />
          {rights.settings ? <Button small icon="edit" title={t('Modifier l’émission')} onPress={() => setSheet('edit')} /> : null}
        </Row>
        {!rights.settings ? <Txt small muted>{t('Seul le propriétaire du compte modifie les réglages de l’émission.')}</Txt> : null}
        {!show.image_url && rights.settings ? <Msg kind="info">{t('Ajoutez l’image de l’émission (Modifier l’émission) : Apple et Spotify la demandent.')}</Msg> : null}
      </Card>
      {note ? <Msg kind="ok">{note}</Msg> : null}

      <ShowListens id={show.id} />

      <H2>{t('Épisodes ({n})', { n: episodes.length })}</H2>
      {episodes.length === 0 ? (
        <Empty title={t('Aucun épisode')} icon="mic"
          action={rights.episodes ? <Button small kind="primary" icon="plus" title={t('Nouvelle publication')} onPress={() => router.push('/new')} /> : undefined}>
          {t('Un épisode naît d’une publication : cochez l’émission dans Nouvelle publication, avec une vidéo ou un son.')}
        </Empty>
      ) : (
        <View style={{ gap: space.md }}>
          {episodes.map(ep => (
            <EpisodeRow key={ep.id} ep={ep} open={openId === ep.id} canEdit={rights.episodes}
              onToggle={() => setOpenId(o => (o === ep.id ? null : ep.id))} onEdit={() => setEditing(ep)} />
          ))}
        </View>
      )}

      {sheet === 'directories' ? (
        <DirectoriesSheet show={show} canEdit={rights.settings} onClose={() => setSheet(null)} onSaved={() => data.reload()} />
      ) : null}
      {sheet === 'feed' ? <FeedSheet id={show.id} slug={show.slug} onClose={() => setSheet(null)} /> : null}
      {sheet === 'edit' ? <ShowSheet show={show} onClose={() => setSheet(null)} onDone={() => { done(t('Émission enregistrée.')); onChanged() }} /> : null}
      {editing ? <EpisodeSheet episode={editing} onClose={() => setEditing(null)} onDone={done} /> : null}
    </>
  )
}
