// Une vidéo trouvée (recherche, thème ou tendances) dans « Nouveau » ; une vidéo qui a déjà un projet mène à lui.
import { Image } from 'expo-image'
import { Pressable, StyleSheet, View } from 'react-native'
import { t } from '../../../../lib/i18n'
import { Icon, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { fmtCount, fmtTime, type JobSummary, type SearchItem } from '../../../../core/apps/clip/jobs/clip.ts'
import { STATUS_PILL } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { TOUCH_MIN } from '../parts/Choice'
import { agoPhrase } from '../parts/home-texts'

export interface ResultRowProps {
  item: SearchItem
  /** Projet déjà fait sur cette vidéo. */
  job?: JobSummary
  /** Liste des tendances : toutes licences, le badge CC signale les vidéos libres. */
  trend: boolean
  /** Limite du jour atteinte : la vidéo ne s'ouvre pas dans la feuille de lancement. */
  blocked: boolean
  now: number
  onPress(): void
  onOpenJob(id: string): void
}

function jobLine(job: JobSummary): string {
  const status = t(STATUS_PILL[job.status]?.label ?? job.status)
  if (!job.done) return t('Déjà un projet · {status}', { status })
  return job.done > 1
    ? t('Déjà un projet · {status} · {n} clips', { status, n: job.done })
    : t('Déjà un projet · {status} · 1 clip', { status })
}

export function ResultRow({ item, job, trend, blocked, now, onPress, onOpenJob }: ResultRowProps) {
  const { c } = useTheme()
  const published = item.published_at ? Date.parse(item.published_at) : NaN
  const when = Number.isFinite(published) ? agoPhrase(published, now) : null
  const title = item.title || t('Vidéo sans titre')
  return (
    <View style={{ gap: 2 }}>
      <Pressable onPress={onPress} disabled={blocked} accessibilityRole="button" accessibilityLabel={title} accessibilityState={{ disabled: blocked }}
        style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, opacity: blocked ? 0.5 : pressed ? 0.7 : 1 })}>
        <View style={{ width: 144, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
          {item.thumbnail ? <Image source={{ uri: item.thumbnail }} style={StyleSheet.absoluteFill} contentFit="cover" /> : null}
          {item.duration != null ? (
            <View style={{ position: 'absolute', right: 4, bottom: 4, backgroundColor: 'rgba(0,0,0,0.75)', borderRadius: 4, paddingHorizontal: 4 }}>
              <Txt size={11} bold color="#fff">{fmtTime(item.duration)}</Txt>
            </View>
          ) : null}
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt bold numberOfLines={2}>{title}</Txt>
          {item.channel ? <Txt small muted numberOfLines={1}>{item.channel}</Txt> : null}
          <Row gap={6} wrap>
            <Txt size={12} muted>
              {t('{n} vues', { n: fmtCount(item.views) })}
              {when ? ` · ${t(when.text, when.vars)}` : ''}
            </Txt>
            {item.license && trend ? (
              <View style={{ borderRadius: 4, paddingHorizontal: 5, backgroundColor: c.okBg }} accessibilityLabel={t('Creative Commons')}>
                <Txt size={11} bold color={c.ok}>CC</Txt>
              </View>
            ) : null}
          </Row>
        </View>
      </Pressable>
      {job ? (
        <Pressable onPress={() => onOpenJob(job.id)} accessibilityRole="link"
          style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: TOUCH_MIN, alignSelf: 'flex-start', opacity: pressed ? 0.6 : 1 })}>
          <Icon name="layers" size={14} color={c.primary} />
          <Txt size={13} color={c.primary} numberOfLines={1} style={{ flexShrink: 1 }}>{jobLine(job)}</Txt>
          <Icon name="right" size={14} color={c.primary} />
        </Pressable>
      ) : null}
    </View>
  )
}
