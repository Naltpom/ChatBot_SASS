// Bandeau des notes sous l'aperçu : moment, montage, meilleur réseau et vues estimées ; le toucher ouvre l'analyse.
import { Pressable, StyleSheet, View } from 'react-native'
import { fmtCount, type Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { PLATFORM, bestPlatform, montageScore, scoreToneStrict } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { t } from '../../../../lib/i18n'
import { Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { useToneColor } from '../../../../ui/pill'

export function ScoreStrip({ clip, onOpen }: { clip: Clip; onOpen(): void }) {
  const { c } = useTheme()
  const best = bestPlatform(clip.kpis)
  const views = best ? clip.kpis?.views?.[best.id] : undefined
  return (
    <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={t('Voir l’analyse du clip')}
      style={({ pressed }) => [styles.strip, { backgroundColor: c.surface, borderColor: c.border, opacity: pressed ? 0.75 : 1 }]}>
      <Score label={t('Moment')} value={clip.score} />
      <Score label={t('Montage')} value={montageScore(clip)} />
      <Kpi label={t('Réseau')} value={best ? t(PLATFORM[best.id]) : '—'} />
      <Kpi label={t('Vues estimées')} value={views ? `~${fmtCount(views.mid)}` : '—'} />
    </Pressable>
  )
}

function Score({ label, value }: { label: string; value: number | null | undefined }) {
  const tone = useToneColor()
  return <Kpi label={label} value={value == null ? '—' : String(value)} color={tone(scoreToneStrict(value))} />
}

function Kpi({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <View style={{ flex: 1, gap: 2, alignItems: 'center' }}>
      <Txt size={11} muted numberOfLines={1}>{label}</Txt>
      <Txt bold color={color} numberOfLines={1}>{value}</Txt>
    </View>
  )
}

const styles = StyleSheet.create({
  strip: { flexDirection: 'row', gap: space.xs, paddingVertical: space.sm, paddingHorizontal: space.xs, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth },
})
