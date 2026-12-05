// Écoutes des podcasts de l'espace affiché, comptées par cm (Spotify, Apple et les autres n'ont pas d'API de
// statistiques pour un flux hébergé ailleurs) : une écoute = un téléchargement d'épisode, une fois par personne et par
// épisode sur 24 h, robots exclus. Par émission : écoutes de la période et au total, par jour (barres), par appli, par
// épisode ; toucher un épisode ouvre la fiche de l'émission sur lui.
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import { getAllStats, type ShowStats } from './api'
import { barShares, clientRows } from './logic.ts'
import { ShowCover } from './ShowCover'
import { fmtDate } from '../../lib/format'
import { t } from '../../lib/i18n'
import { useLoad, useSession } from '../../lib/session'
import { Button, Card, Divider, Empty, Icon, Msg, Row, Screen, Seg, Skeleton, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'

const BARS_HEIGHT = 72

function Bars({ days }: { days: ShowStats['by_day'] }) {
  const { c } = useTheme()
  const shares = barShares(days)
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={t('Écoutes par jour')}
      style={{ height: BARS_HEIGHT, flexDirection: 'row', alignItems: 'flex-end', gap: days.length > 120 ? 0 : 1 }}>
      {days.map((d, i) => (
        <View key={d.day} style={{ flex: 1, height: Math.max(2, shares[i] * BARS_HEIGHT), borderTopLeftRadius: 2, borderTopRightRadius: 2,
          backgroundColor: d.downloads ? c.primary : c.surface3 }} />
      ))}
    </View>
  )
}

function Figure({ label, value }: { label: string; value: number }) {
  return (
    <View style={{ flexGrow: 1, flexBasis: 60, gap: 2 }}>
      <Txt small muted>{label}</Txt>
      <Txt bold>{String(value)}</Txt>
    </View>
  )
}

function EpisodeLine({ e, onOpen }: { e: ShowStats['episodes'][number]; onOpen: () => void }) {
  const { c } = useTheme()
  const released = e.publish_at ? t('Date de sortie : {date}', { date: fmtDate(e.publish_at) }) : ''
  const figures = `${t('7 jours')} ${e.last_7d}, ${t('Période')} ${e.period}, ${t('Total')} ${e.total}`
  const label = [e.title, released, figures].filter(Boolean).join('. ')
  return (
    <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={label}
      style={({ pressed }) => ({ gap: space.sm, paddingVertical: space.sm, opacity: pressed ? 0.7 : 1 })}>
      <Row gap={space.sm}>
        <View style={{ flex: 1, minWidth: 0 }}><Txt bold numberOfLines={2}>{e.title}</Txt></View>
        <Icon name="right" size={18} color={c.muted} />
      </Row>
      {released ? <Txt small muted>{released}</Txt> : null}
      <Row gap={space.sm} wrap style={{ alignItems: 'flex-start' }}>
        <Figure label={t('7 jours')} value={e.last_7d} />
        <Figure label={t('Période')} value={e.period} />
        <Figure label={t('Total')} value={e.total} />
      </Row>
    </Pressable>
  )
}

function ShowListens({ s, onOpen }: { s: ShowStats; onOpen: (episodeId?: number) => void }) {
  const { c } = useTheme()
  const clients = clientRows(s.clients)
  return (
    <Card>
      <Pressable onPress={() => onOpen()} accessibilityRole="button" accessibilityLabel={s.show.title}
        style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1 })}>
        <Row gap={space.md}>
          <ShowCover url={s.show.image_url} size={44} />
          <View style={{ flex: 1, minWidth: 0 }}><Txt bold size={17} numberOfLines={2} accessibilityRole="header">{s.show.title}</Txt></View>
          <Icon name="right" size={18} color={c.muted} />
        </Row>
      </Pressable>
      <Row gap={space.lg} wrap>
        <Txt><Txt bold size={20}>{String(s.period)}</Txt> {t('écoute(s) sur la période')}</Txt>
        <Txt small muted>{t('{n} au total', { n: s.total })}</Txt>
      </Row>
      <Bars days={s.by_day} />
      {clients.length ? (
        <Row gap={4} wrap>
          {clients.map(x => (
            <View key={x.key} style={{ maxWidth: '100%', paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: c.surface2 }}>
              <Txt size={12} numberOfLines={1}>{`${t(x.label)} · ${x.n}`}</Txt>
            </View>
          ))}
        </Row>
      ) : null}
      {s.episodes.length ? (
        <View>
          {s.episodes.map((e, i) => (
            <View key={e.id}>
              {i ? <Divider /> : null}
              <EpisodeLine e={e} onOpen={() => onOpen(e.id)} />
            </View>
          ))}
        </View>
      ) : null}
    </Card>
  )
}

export function PodcastStatsScreen() {
  const router = useRouter()
  const { org } = useSession()
  const [days, setDays] = useState(30)
  const st = useLoad(() => getAllStats(org, days), [org, days], 'podcasts.stats')
  const [pulling, setPulling] = useState(false)
  useEffect(() => { if (!st.loading) setPulling(false) }, [st.loading])
  const refresh = () => { setPulling(true); st.reload() }
  const shows = st.data?.shows || []
  // Les chiffres de la période précédente restent affichés, estompés, jusqu'à l'arrivée des nouveaux.
  const stale = !!st.data && st.data.days !== days
  const open = (id: number, episode?: number) => router.push({
    pathname: '/podcasts/[id]', params: episode ? { id: String(id), episode: String(episode) } : { id: String(id) },
  })
  return (
    <Screen onRefresh={refresh} refreshing={pulling}>
      <Txt small muted>{t('Écoutes des podcasts, comptées par cm : une par personne et par épisode sur 24 h, robots exclus.')}</Txt>
      <Seg label={t('Période')} value={days} onChange={setDays}
        options={[[7, t('{n} j', { n: 7 })], [30, t('{n} j', { n: 30 })], [90, t('{n} j', { n: 90 })], [365, t('1 an')]]} />
      {st.error ? <Msg kind="err">{st.error}</Msg> : null}
      {!st.data && !st.error ? <Skeleton h={160} n={2} /> : null}
      {st.data && !shows.length ? (
        <Empty title={t('Aucun podcast')} icon="mic"
          action={<Button kind="primary" small icon="mic" title={t('Podcasts')} onPress={() => router.navigate('/podcasts')} />}>
          {t('Les écoutes de vos émissions s’afficheront ici.')}
        </Empty>
      ) : null}
      <View style={{ gap: space.md, opacity: stale ? 0.5 : 1 }}>
        {shows.map(s => <ShowListens key={s.show.id} s={s} onOpen={episode => open(s.show.id, episode)} />)}
      </View>
    </Screen>
  )
}
