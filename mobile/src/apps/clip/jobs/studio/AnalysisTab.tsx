// Onglet Analyse du studio : réglages choisis par l'IA, notes détaillées du moment et du montage, réseaux et vues
// estimées, conseils.
import type { ReactNode } from 'react'
import { StyleSheet, View } from 'react-native'
import { fmtCount, type AiSettings, type Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { PLATFORM, SUB, adviceOf, montageChecks, montageScore, platformsByFit, scoreToneStrict } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { aiSettingRows } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { t } from '../../../../lib/i18n'
import { Card, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { Pill, useToneColor } from '../../../../ui/pill'

/** `aiSettings` : réglages du clip du serveur, choisis par l'IA en « Clips + montage ». */
export function AnalysisTab({ clip, aiSettings }: { clip: Clip; aiSettings?: AiSettings }) {
  const { c } = useTheme()
  const sc = clip.scores || {}
  const subs = SUB.filter(([k]) => typeof sc[k] === 'number')
  const k = clip.kpis
  const checks = montageChecks(clip.montage_kpi)
  const platforms = platformsByFit(k)
  const advice = adviceOf(clip)
  const why = sc.why || clip.reason
  return (
    <View style={{ gap: space.lg }}>
      <AiSettingsList settings={aiSettings} />
      <Block title={t('Moment')} score={clip.score} hint={sc.estimated ? t('Estimé sans IA (pics d’audience, débit, questions).') : undefined}>
        {subs.length
          ? subs.map(([key, label, help]) => <Bar key={key} label={t(label)} help={t(help)} value={sc[key] as number} />)
          : <Txt small muted>{t('Notes détaillées : disponibles sur les nouveaux projets.')}</Txt>}
        {why ? <Txt small>{why}</Txt> : null}
      </Block>
      <Block title={t('Montage')} score={montageScore(clip)}>
        {checks.length
          ? checks.map(([key, ch]) => (
            <Row key={key} style={{ alignItems: 'flex-start' }}>
              <Txt small bold color={ch.ok ? c.ok : c.warn} style={{ width: 14 }}>{ch.ok ? '✓' : '!'}</Txt>
              <Txt small style={{ flex: 1 }}>{ch.note}</Txt>
              <Txt size={12} muted>{`${Math.round(ch.points)}/${ch.max}`}</Txt>
            </Row>
          ))
          : <Txt small muted>{t('Le montage est noté à la création du projet et après chaque retouche.')}</Txt>}
      </Block>
      {platforms.length ? (
        <View style={{ gap: space.sm }}>
          <Txt small bold>{t('Réseaux et vues estimées')}</Txt>
          {platforms.map(pl => {
            const v = k?.views?.[pl.id]
            const note = [pl.why, k?.duration_ok?.[pl.id]?.note].filter(Boolean).join(' · ')
            return (
              <View key={pl.id} style={{ gap: 4 }}>
                <Row>
                  <Txt small bold style={{ width: 64 }}>{t(PLATFORM[pl.id])}</Txt>
                  <Track value={pl.fit} color={c.primary} />
                  <Txt small style={{ minWidth: 96, textAlign: 'right' }}>{v ? `${fmtCount(v.low)} – ${fmtCount(v.high)}` : '—'}</Txt>
                </Row>
                {note ? <Txt size={12} muted>{note}</Txt> : null}
              </View>
            )
          })}
          {k?.basis ? <Txt size={12} muted>{k.basis}</Txt> : null}
          {k?.confidence ? (
            <Row gap={6}>
              <Txt size={12} muted>{t('Fiabilité de l’estimation')}</Txt>
              <Pill tone={k.confidence === 'bonne' ? 'ok' : k.confidence === 'moyenne' ? 'warn' : 'muted'}>{t(k.confidence)}</Pill>
            </Row>
          ) : null}
        </View>
      ) : null}
      {advice.length ? (
        <View style={{ gap: 6 }}>
          <Txt small bold>{t('Conseils')}</Txt>
          {advice.map((a, i) => <Txt key={i} small>{`• ${a}`}</Txt>)}
        </View>
      ) : null}
    </View>
  )
}

/** Réglages choisis par l'IA pour ce clip, avec leur raison. */
function AiSettingsList({ settings }: { settings?: AiSettings }) {
  const rows = aiSettingRows(settings)
  if (!rows.length) return null
  return (
    <Card style={{ gap: space.sm }}>
      <Txt bold accessibilityRole="header">{t('Réglages choisis par l’IA')}</Txt>
      {rows.map(r => (
        <View key={r.key} style={{ gap: 1 }}>
          <Txt small>{t('{label} : {detail}', { label: t(r.label), detail: t(r.value.text, r.value.vars) })}</Txt>
          {r.reason ? <Txt size={12} muted>{r.reason}</Txt> : null}
        </View>
      ))}
    </Card>
  )
}

function Block({ title, score, hint, children }: { title: string; score: number | null | undefined; hint?: string; children: ReactNode }) {
  const tone = useToneColor()
  return (
    <Card>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt bold>{title}</Txt>
        <Txt bold color={tone(scoreToneStrict(score))}>{score == null ? '—' : t('{n}/100', { n: score })}</Txt>
      </Row>
      {hint ? <Txt size={12} muted>{hint}</Txt> : null}
      {children}
    </Card>
  )
}

function Bar({ label, help, value }: { label: string; help: string; value: number }) {
  const tone = useToneColor()
  return (
    <View accessible accessibilityLabel={`${label} : ${value}/100. ${help}`} style={{ gap: 2 }}>
      <Row>
        <Txt small style={{ width: 84 }}>{label}</Txt>
        <Track value={value} color={tone(scoreToneStrict(value))} />
        <Txt small bold style={{ minWidth: 28, textAlign: 'right' }}>{value}</Txt>
      </Row>
    </View>
  )
}

function Track({ value, color }: { value: number; color: string }) {
  const { c } = useTheme()
  return (
    <View style={[styles.track, { backgroundColor: c.surface3 }]}>
      <View style={{ width: `${Math.max(2, Math.min(100, value))}%`, height: '100%', borderRadius: radius.sm, backgroundColor: color }} />
    </View>
  )
}

const styles = StyleSheet.create({
  track: { flex: 1, height: 8, borderRadius: radius.sm, overflow: 'hidden' },
})
