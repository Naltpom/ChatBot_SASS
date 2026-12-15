// Écoutes d'une émission, comptées par cm (Spotify, Apple et les autres n'ont pas d'API de statistiques pour un flux
// hébergé ailleurs) : une écoute = un téléchargement d'épisode, une fois par personne et par épisode sur 24 h, robots
// exclus. Sur la période choisie : total, par jour (barres), par appli, par épisode.
import { useState } from 'react'
import { View } from 'react-native'
import { getShowStats, type PodcastStats } from './api'
import { barShares, clientRows } from './logic.ts'
import { fmtDate } from '../../../../lib/format'
import { t } from '../../../../lib/i18n'
import { useLoad } from '../../../../lib/session'
import { Card, Divider, Label, Msg, Row, Seg, Skeleton, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'

const BARS_HEIGHT = 72

function Bars({ days }: { days: PodcastStats['by_day'] }) {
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

function EpisodeLine({ e }: { e: PodcastStats['episodes'][number] }) {
  const released = e.publish_at ? t('Date de sortie : {date}', { date: fmtDate(e.publish_at) }) : ''
  const figures = `${t('7 jours')} ${e.last_7d}, ${t('Période')} ${e.period}, ${t('Total')} ${e.total}`
  return (
    <View accessible accessibilityLabel={[e.title, released, figures].filter(Boolean).join('. ')} style={{ gap: space.sm, paddingVertical: space.sm }}>
      <Txt bold numberOfLines={2}>{e.title}</Txt>
      {released ? <Txt small muted>{released}</Txt> : null}
      <Row gap={space.sm} wrap style={{ alignItems: 'flex-start' }}>
        <Figure label={t('7 jours')} value={e.last_7d} />
        <Figure label={t('Période')} value={e.period} />
        <Figure label={t('Total')} value={e.total} />
      </Row>
    </View>
  )
}

/** Carte « Écoutes » de la fiche du compte d'une émission. */
export function ShowListens({ id }: { id: number }) {
  const { c } = useTheme()
  const [days, setDays] = useState(30)
  const st = useLoad(() => getShowStats(id, days), [id, days], 'podcasts.stats')
  const s = st.data
  const clients = s ? clientRows(s.clients) : []
  // Les chiffres de la période précédente restent affichés, estompés, jusqu'à l'arrivée des nouveaux.
  const stale = !!s && s.days != null && s.days !== days
  return (
    <Card>
      <Label>{t('Écoutes')}</Label>
      <Txt small muted>{t('Comptées par cm : une par personne et par épisode sur 24 h, robots exclus.')}</Txt>
      <Seg label={t('Période')} value={days} onChange={setDays}
        options={[[7, t('{n} j', { n: 7 })], [30, t('{n} j', { n: 30 })], [90, t('{n} j', { n: 90 })], [365, t('1 an')]]} />
      {st.error ? <Msg kind="err">{st.error}</Msg> : null}
      {!s && !st.error ? <Skeleton h={120} n={1} /> : null}
      {s ? (
        <View style={{ gap: space.md, opacity: stale ? 0.5 : 1 }}>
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
                  <EpisodeLine e={e} />
                </View>
              ))}
            </View>
          ) : null}
        </View>
      ) : null}
    </Card>
  )
}
