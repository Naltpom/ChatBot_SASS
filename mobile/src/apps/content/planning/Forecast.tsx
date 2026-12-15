// Planning : KPI prédictifs sous chaque publication (bouton « Prévisions », éteint par défaut, retenu sur l'appareil
// comme le thème). Lecture seule : écrits par les routines ou le MCP (docs/CM_ROUTINES.md §12), jamais par l'app.
// Lecture (04/12/2026) : le RÉEL est le gros chiffre coloré (vert mieux que prévu, bleu comme prévu, rouge moins bien),
// la PRÉVISION est en violet (barre de la fourchette, trait du chiffre le plus probable) ; avant l'horizon, « dans 2 j ».
// Règles communes au site : core/socle/forecast.ts (shared/cm-core). Comme cm/src/apps/content/planning/PlanningForecast.tsx.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useEffect, useState, type ReactNode } from 'react'
import { StyleSheet, View } from 'react-native'
import {
  basis, footKey, FORECAST_KEY, grid, missingReason, today, HORIZON_LABEL, HORIZONS, METRIC_LABEL, overall, parseShown, pct, range, scale, shownValue,
  signed, sourceLabel, tone, TONE_LABEL, until, withForecast, type Forecast, type ForecastKpi, type Tone,
} from '../../../core/socle/forecast.ts'
import { PLATFORM_LABEL, type CalendarItem } from '../../../lib/api'
import { fmtDateTime, short } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { PlatformLogo, Row, Txt } from '../../../ui/kit'
import { GROUP_HEX, radius, space, useTheme } from '../../../ui/theme'

/** Bouton « Prévisions » retenu sur l'appareil (éteint par défaut). */
export function useForecastShown(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(false)
  useEffect(() => { AsyncStorage.getItem(FORECAST_KEY).then(v => setOn(parseShown(v))).catch(() => {}) }, [])
  const set = (v: boolean) => { setOn(v); AsyncStorage.setItem(FORECAST_KEY, shownValue(v)).catch(() => {}) }
  return [on, set]
}

const n = (v: number) => short(Math.round(v))
const SHORT_H: Record<number, string> = { 24: '24 h', 72: '72 h', 168: '7 jours' }

/** Couleurs : réel (ton) et prévision (violet). */
function usePv() {
  const { c, dark } = useTheme()
  const tones: Record<Tone, string> = { good: c.ok, normal: dark ? '#0a84ff' : GROUP_HEX.blue, bad: c.danger }
  const fc = dark ? '#bf5af2' : GROUP_HEX.purple
  return { c, tones, fc, band: fc + '4D' }
}

function Pill({ tn, pending }: { tn: Tone | null; pending: string }) {
  const { c, tones } = usePv()
  const col = tn ? tones[tn] : c.muted
  return (
    <View style={{ paddingHorizontal: 9, paddingVertical: 3, borderRadius: 999, backgroundColor: tn ? col + '22' : c.surface2 }}>
      <Txt size={12} bold color={col}>{tn === 'good' ? '↑ ' : tn === 'bad' ? '↓ ' : ''}{tn ? t(TONE_LABEL[tn]) : pending}</Txt>
    </View>
  )
}

/** Une ligne « Vues » : horizon, barre de la fourchette, réel (ou « dans 2 j ») ; dessous, le prévu. */
function ViewLine({ k, max, at }: { k: ForecastKpi; max: number; at: string }) {
  const { c, tones, fc, band } = usePv()
  const tn = tone(k)
  const left = until(at, k.horizon_h)
  const lo = pct(k.low, max), hi = pct(k.high, max)
  const r = range({ low: Math.round(k.low), high: Math.round(k.high) }, short)
  return (
    <View accessible style={{ gap: 4 }}
      accessibilityLabel={[t(SHORT_H[k.horizon_h]), k.actual && tn ? `${n(k.actual.value)}, ${t(TONE_LABEL[tn])}` : left ? t(left.key, { n: left.n }) : '',
        t('prévu ≈ {n}', { n: n(k.mid) }), t('fourchette {r}', { r })].filter(Boolean).join(', ')}>
      <View style={st.vline}>
        <Txt size={12} bold muted style={{ width: 56 }}>{t(SHORT_H[k.horizon_h])}</Txt>
        <View style={[st.bar, { backgroundColor: k.actual ? c.surface3 : c.surface2 }]}>
          <View style={[st.band, { left: `${lo}%`, width: `${Math.max(1.5, hi - lo)}%`, backgroundColor: band }]} />
          <View style={[st.mid, { left: `${pct(k.mid, max)}%`, backgroundColor: fc }]} />
          {k.actual && tn ? <View style={[st.dot, { left: `${pct(k.actual.value, max)}%`, backgroundColor: tones[tn], borderColor: c.surface }]} /> : null}
        </View>
        {k.actual && tn
          ? <Txt size={16} bold color={tones[tn]} style={[st.num, st.real]}>{n(k.actual.value)}</Txt>
          : <Txt size={13} bold color={c.faint} style={[st.num, st.real]}>{left ? t(left.key, { n: left.n }) : '—'}</Txt>}
      </View>
      <Txt size={11} color={fc} style={[st.num, { marginLeft: 64 }]} numberOfLines={1}>
        {t('prévu ≈ {n}', { n: n(k.mid) })} <Txt size={11} muted>({r}){k.revised ? ` · ${t('révisée ≈ {n}', { n: n(k.revised.mid) })}` : ''}</Txt>
      </Txt>
    </View>
  )
}

/** Petite mesure (j'aime, abonnés) au dernier horizon connu, sinon au premier : « 12 / prévu 1 ». */
function SmallLine({ metric, cells }: { metric: ForecastKpi['metric']; cells: (ForecastKpi | null)[] }) {
  const { tones } = usePv()
  const known = cells.filter((k): k is ForecastKpi => !!k?.actual)
  const k = known.at(-1) || cells.find(Boolean)
  if (!k) return null
  const tn = tone(k)
  return (
    <Row gap={6} style={{ justifyContent: 'space-between' }}>
      <Txt size={13} bold muted numberOfLines={1} style={{ flexShrink: 1 }}>{t(METRIC_LABEL[metric])} ({t(HORIZON_LABEL[k.horizon_h])})</Txt>
      <Txt size={13} style={st.num}>
        {k.actual && tn ? <Txt size={13} bold color={tones[tn]}>{signed(metric, k.actual.value, short)} </Txt> : null}
        <Txt size={13} muted>{k.actual ? '/ ' : ''}{t('prévu {n}', { n: signed(metric, k.mid, short) })}</Txt>
      </Txt>
    </Row>
  )
}

function One({ item, f }: { item: CalendarItem; f: Forecast }) {
  const { c } = useTheme()
  const rows = grid(f)
  const views = rows.find(r => r.metric === 'views')
  const others = rows.filter(r => r.metric !== 'views')
  const max = views ? scale(views.cells) : 1
  const notOut = !!until(item.at, 0)
  const b = basis(f.note)
  const first = views?.cells[0], last = views?.cells[2] || views?.cells[1]
  const now = today({ at: item.at, views: item.kind === 'video' ? item.views : null })
  return (
    <View style={[st.card, { backgroundColor: c.surface, borderColor: c.border }]}
      accessibilityLabel={t('Prévision {platform}', { platform: PLATFORM_LABEL[item.platform] })}>
      <Row gap={8}>
        <PlatformLogo platform={item.platform} size={18} />
        <Txt size={14} bold style={{ flex: 1 }}>{PLATFORM_LABEL[item.platform]}</Txt>
        <Pill tn={overall(f)} pending={notOut ? t('Pas encore sortie') : t('Chiffres à venir')} />
      </Row>
      {notOut && first && last ? (
        <Txt size={14} style={{ lineHeight: 20 }}>{t('On attend environ {a} vues le premier jour et {b} au bout d’une semaine (sans doute entre {lo} et {hi}).',
          { a: n(first.mid), b: n(last.mid), lo: n(last.low), hi: n(last.high) })}</Txt>
      ) : null}
      {views ? (
        <View style={{ gap: 8 }}>
          <Txt size={11} bold muted style={{ letterSpacing: 0.5 }}>{t('Vues').toUpperCase()}</Txt>
          {now ? (
            <Txt size={13}>{t('Aujourd’hui')} : <Txt size={13} bold style={st.num}>{t('{n} vues', { n: short(now.views) })}</Txt>{' '}
              <Txt size={13} muted>({now.days ? t('J+{n}', { n: now.days }) : t('sortie aujourd’hui')})</Txt></Txt>
          ) : null}
          {views.cells.map((k, i) => k ? <ViewLine key={HORIZONS[i]} k={k} max={max} at={item.at} /> : null)}
        </View>
      ) : null}
      {others.length ? (
        <View style={{ gap: 6, paddingTop: 8, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.border }}>
          {others.map(r => <SmallLine key={r.metric} metric={r.metric} cells={r.cells} />)}
        </View>
      ) : null}
      <Txt size={11} faint>
        {t(footKey(f), { date: f.made_at ? fmtDateTime(f.made_at) : '' })}
        {b ? ` ${t(b.key, { n: b.n })}` : ''}{f.source.startsWith('mcp:') ? ` · ${t(sourceLabel(f.source))}` : ''}
      </Txt>
    </View>
  )
}

function Legend() {
  const { tones, fc, band } = usePv()
  const dot = (col: string) => <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: col }} />
  const item = (mark: ReactNode, label: string) => <Row gap={5} key={label}>{mark}<Txt size={11} muted>{t(label)}</Txt></Row>
  return (
    <View importantForAccessibility="no-hide-descendants" accessibilityElementsHidden
      style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12, rowGap: 4, paddingHorizontal: 2 }}>
      {item(<View style={{ width: 18, height: 8, borderRadius: 4, backgroundColor: band }} />, 'fourchette prévue')}
      {item(<View style={{ width: 2, height: 12, backgroundColor: fc }} />, 'chiffre le plus probable')}
      {item(dot(tones.good), 'mieux')}
      {item(dot(tones.normal), 'comme prévu')}
      {item(dot(tones.bad), 'moins bien')}
    </View>
  )
}

/** Pas de prévision : pourquoi (réseau non suivi, calculée ce soir, sortie avant les prévisions, pas assez d'historique). */
function NoForecast({ items }: { items: CalendarItem[] }) {
  const { c } = useTheme()
  return (
    <View style={{ padding: space.sm, borderRadius: radius.sm, borderWidth: 1, borderStyle: 'dashed', borderColor: c.borderStrong }}>
      <Txt size={12} muted style={{ lineHeight: 17 }}>{t(missingReason(items.map(i => i.platform), items[0]?.at))}</Txt>
    </View>
  )
}

/** Prévisions d'une ligne du planning (une vidéo sur une ou plusieurs plateformes). */
export function ForecastBlock({ items }: { items: CalendarItem[] }) {
  const list = withForecast(items)
  return (
    <View accessibilityRole="summary" accessibilityLabel={t('Prévisions')} style={{ marginLeft: space.md, marginBottom: space.sm, gap: space.sm }}>
      {list.length
        ? <>{list.map(i => <One key={`${i.kind}-${i.id}`} item={i} f={i.forecast} />)}<Legend /></>
        : <NoForecast items={items} />}
    </View>
  )
}

const st = StyleSheet.create({
  card: { padding: space.md, gap: space.md, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2 },
  vline: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  bar: { flex: 1, height: 10, borderRadius: 5 },
  band: { position: 'absolute', top: 0, bottom: 0, borderRadius: 5 },
  mid: { position: 'absolute', top: -2, width: 2, height: 14, marginLeft: -1 },
  dot: { position: 'absolute', top: -3, width: 16, height: 16, marginLeft: -8, borderRadius: 8, borderWidth: 2 },
  real: { width: 64, textAlign: 'right' },
  num: { fontVariant: ['tabular-nums'] },
})
