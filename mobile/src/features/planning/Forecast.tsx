// Planning : KPI prédictifs sous chaque publication (bouton « Prévisions », éteint par défaut, retenu sur l'appareil
// comme le thème). Lecture seule : écrits par les routines ou le MCP (docs/CM_ROUTINES.md §12), jamais par l'app.
// Règles communes au site : core/forecast.ts (shared/cm-core). Comme cm/src/pages/PlanningForecast.tsx.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useEffect, useState } from 'react'
import { StyleSheet, View } from 'react-native'
import {
  FORECAST_KEY, grid, HORIZON_LABEL, HORIZONS, METRIC_LABEL, parseShown, range, shownValue, sourceLabel, STAGE_LABEL, verdict,
  VERDICT_LABEL, VERDICT_MARK, withForecast, type Forecast, type ForecastKpi,
} from '../../core/forecast.ts'
import { PLATFORM_LABEL, type CalendarItem } from '../../lib/api'
import { fmtDateTime, short } from '../../lib/format'
import { t } from '../../lib/i18n'
import { PlatformLogo, Row, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'

/** Bouton « Prévisions » retenu sur l'appareil (éteint par défaut). */
export function useForecastShown(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(false)
  useEffect(() => { AsyncStorage.getItem(FORECAST_KEY).then(v => setOn(parseShown(v))).catch(() => {}) }, [])
  const set = (v: boolean) => { setOn(v); AsyncStorage.setItem(FORECAST_KEY, shownValue(v)).catch(() => {}) }
  return [on, set]
}

const n = (v: number) => short(Math.round(v))

function Cell({ k }: { k: ForecastKpi | null }) {
  const { c } = useTheme()
  if (!k) return <View style={st.cell}><Txt small faint>—</Txt></View>
  const v = verdict(k)
  const color = v === 'hit' ? c.ok : v ? c.warn : c.muted
  return (
    <View style={st.cell} accessible
      accessibilityLabel={[n(k.mid), range({ low: Math.round(k.low), high: Math.round(k.high) }, short),
        k.revised ? t('révisée {n}', { n: n(k.revised.mid) }) : '',
        k.actual && v ? `${t('réel {n}', { n: n(k.actual.value) })}, ${t(VERDICT_LABEL[v])}` : ''].filter(Boolean).join(', ')}>
      <Txt bold size={14} style={st.num}>{n(k.mid)}</Txt>
      <Txt size={11} muted style={st.num} numberOfLines={1}>{range({ low: Math.round(k.low), high: Math.round(k.high) }, short)}</Txt>
      {k.revised ? <Txt size={11} color={c.accent} style={st.num} numberOfLines={1}>{t('révisée {n}', { n: n(k.revised.mid) })}</Txt> : null}
      {k.actual && v ? (
        <Txt size={11} bold color={color} style={st.num} numberOfLines={1}>{t('réel {n}', { n: n(k.actual.value) })} {VERDICT_MARK[v]}</Txt>
      ) : null}
    </View>
  )
}

function One({ item, f }: { item: CalendarItem; f: Forecast }) {
  const { c } = useTheme()
  const rows = grid(f)
  return (
    <View style={{ gap: 6 }} accessibilityLabel={t('Prévision {platform}', { platform: PLATFORM_LABEL[item.platform] })}>
      <Row gap={6} wrap>
        <PlatformLogo platform={item.platform} size={14} />
        <Txt size={12} bold>{t(STAGE_LABEL[f.stage])}</Txt>
        <Txt size={12} muted numberOfLines={1} style={{ flexShrink: 1 }}>· {t(sourceLabel(f.source))}{f.made_at ? ` · ${fmtDateTime(f.made_at)}` : ''}</Txt>
      </Row>
      {rows.length ? (
        <View style={{ gap: 4 }}>
          <View style={st.line}>
            <View style={st.label} />
            {HORIZONS.map(h => <View key={h} style={st.cell}><Txt size={11} bold muted>{HORIZON_LABEL[h]}</Txt></View>)}
          </View>
          {rows.map(r => (
            <View key={r.metric} style={[st.line, { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.border, paddingTop: 4 }]}>
              <View style={st.label}><Txt size={12} muted numberOfLines={2}>{t(METRIC_LABEL[r.metric])}</Txt></View>
              {r.cells.map((k, i) => <Cell key={i} k={k} />)}
            </View>
          ))}
        </View>
      ) : null}
      {f.note ? <Txt size={11} faint numberOfLines={3}>{f.note}</Txt> : null}
    </View>
  )
}

/** Prévisions d'une ligne du planning (une vidéo sur une ou plusieurs plateformes). */
export function ForecastBlock({ items }: { items: CalendarItem[] }) {
  const { c } = useTheme()
  const list = withForecast(items)
  return (
    <View accessibilityRole="summary" accessibilityLabel={t('Prévisions')}
      style={{ marginTop: -2, marginLeft: space.md, padding: space.md, gap: space.md, borderRadius: radius.md,
        backgroundColor: c.surface2, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.border }}>
      {list.length
        ? list.map(i => <One key={`${i.kind}-${i.id}`} item={i} f={i.forecast} />)
        : <Txt size={12} muted>{t('Pas encore de prévision pour cette publication.')}</Txt>}
    </View>
  )
}

const st = StyleSheet.create({
  line: { flexDirection: 'row', alignItems: 'flex-start', gap: 6 },
  label: { width: 78 },
  cell: { flex: 1, minWidth: 0, gap: 1 },
  num: { fontVariant: ['tabular-nums'] },
})
