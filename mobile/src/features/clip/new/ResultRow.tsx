// Une vidéo trouvée (recherche, thème ou tendances) dans l'onglet « Nouveau » de Clip Maker.
import { Image } from 'expo-image'
import { Linking, Pressable, StyleSheet, View } from 'react-native'
import { t } from '../../../lib/i18n'
import { Icon, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { ago, fmtCount, fmtTime, originLabel, type JobSummary, type SearchItem } from '../../../core/clip.ts'
import { STATUS_PILL } from '../../../core/clip-jobs.ts'

export interface ResultRowProps {
  item: SearchItem
  /** Projet déjà fait sur cette vidéo. */
  job?: JobSummary
  /** Liste des tendances : toutes licences, le badge CC signale les vidéos libres. */
  trend: boolean
  onPress(): void
  onOpenJob(id: string): void
}

// `ago` rend « il y a 3 h » ou « il y a 2 j » : le nombre est repris pour la phrase traduite.
function agoText(iso: string | null | undefined): string {
  const s = ago(iso)
  const m = /^il y a (\d+) (h|j)$/.exec(s)
  if (!m) return t(s)
  return m[2] === 'h' ? t('il y a {n} h', { n: m[1] }) : t('il y a {n} j', { n: m[1] })
}

function jobLine(job: JobSummary): string {
  const status = t(STATUS_PILL[job.status]?.label ?? job.status)
  if (!job.done) return t('Déjà un projet · {status} · ouvrir', { status })
  return job.done > 1
    ? t('Déjà un projet · {status} · {n} clips · ouvrir', { status, n: job.done })
    : t('Déjà un projet · {status} · 1 clip · ouvrir', { status })
}

export function ResultRow({ item, job, trend, onPress, onOpenJob }: ResultRowProps) {
  const { c } = useTheme()
  const when = item.published_at ? agoText(item.published_at) : ''
  return (
    <View style={{ gap: 6 }}>
      <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={item.title || t('Vidéo sans titre')}
        style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, opacity: pressed ? 0.7 : 1 })}>
        <View style={{ width: 144, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
          {item.thumbnail ? <Image source={{ uri: item.thumbnail }} style={StyleSheet.absoluteFill} contentFit="cover" /> : null}
          {item.duration != null ? (
            <View style={{ position: 'absolute', right: 4, bottom: 4, backgroundColor: 'rgba(0,0,0,0.75)', borderRadius: 4, paddingHorizontal: 4 }}>
              <Txt size={11} bold color="#fff">{fmtTime(item.duration)}</Txt>
            </View>
          ) : null}
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt bold numberOfLines={2}>{item.title || t('Vidéo sans titre')}</Txt>
          {item.channel ? <Txt small muted numberOfLines={1}>{item.channel}</Txt> : null}
          <Row gap={6} wrap>
            <Txt small>
              <Txt small bold>{t('{n} vues', { n: fmtCount(item.views) })}</Txt>
              {when ? <Txt small muted>{` · ${when}`}</Txt> : null}
            </Txt>
            {item.license && trend ? (
              <View style={{ borderRadius: 4, paddingHorizontal: 5, backgroundColor: c.okBg }} accessibilityLabel={t('Creative Commons')}>
                <Txt size={11} bold color={c.ok}>CC</Txt>
              </View>
            ) : null}
          </Row>
        </View>
      </Pressable>
      <Row gap={space.md} wrap>
        <Pressable onPress={() => { Linking.openURL(item.url).catch(() => {}) }} accessibilityRole="link" hitSlop={6}
          style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
          <Txt size={12} color={c.primary}>{t(originLabel(item.url))}</Txt>
          <Icon name="external" size={13} color={c.primary} />
        </Pressable>
        {job ? (
          <Pressable onPress={() => onOpenJob(job.id)} accessibilityRole="link" hitSlop={6}
            style={{ flexDirection: 'row', alignItems: 'center', gap: 4, flexShrink: 1 }}>
            <Icon name="layers" size={13} color={c.primary} />
            <Txt size={12} color={c.primary} numberOfLines={1}>{jobLine(job)}</Txt>
          </Pressable>
        ) : null}
      </Row>
    </View>
  )
}
