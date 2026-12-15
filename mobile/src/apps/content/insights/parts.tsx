// Briques d'interface des écrans Stats, Vidéos et Fiche vidéo.
import { Pressable, View } from 'react-native'
import { PLATFORM_LABEL, type Platform, type Video } from '../../../lib/api'
import { fmtDate, short } from '../../../lib/format'
import { Chip, Icon, PlatformLogo, Row, Txt, type IconName } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { providesMetric, viewsCount, viewsWord } from './logic'
import { ChipRow, Thumb } from '../../../ui/lists'
import { t } from '../../../lib/i18n'

/** Puces Toutes / TikTok / YouTube / Instagram / Threads / Facebook. */
export function PlatformChips({ value, onChange, platforms }: { value: '' | Platform; onChange: (p: '' | Platform) => void; platforms: Platform[] }) {
  const LABEL = PLATFORM_LABEL
  return (
    <ChipRow label={t('Plateforme')}>
      <Chip label={t('Toutes')} selected={value === ''} onPress={() => onChange('')} />
      {platforms.map(p => <Chip key={p} label={LABEL[p]} selected={value === p} onPress={() => onChange(p)} left={<PlatformLogo platform={p} size={14} />} />)}
    </ChipRow>
  )
}

/** Chiffres d'une vidéo en ligne : vues (« écoutes » d'un podcast), j'aime, commentaires, partages, enregistrements ;
 *  les j'aime seulement si la plateforme en donne. */
export function Metrics({ v }: { v: Pick<Video, 'platform' | 'views' | 'likes' | 'comments' | 'shares' | 'saves'> }) {
  const { c } = useTheme()
  const parts: [IconName, number | null, string][] = [['eye', v.views, t(viewsWord(v.platform))]]
  if (providesMetric(v.platform, 'likes')) parts.push(['heart', v.likes, t('j’aime')])
  if (v.comments != null) parts.push(['comment', v.comments, t('commentaires')])
  if (v.shares != null) parts.push(['share', v.shares, t('partages')])
  if (v.saves != null) parts.push(['bookmark', v.saves, t('enregistrements')])
  return (
    <Row gap={10} wrap>
      {parts.map(([icon, n, what]) => (
        <View key={icon} accessible accessibilityLabel={`${short(n)} ${what}`} style={{ flexDirection: 'row', alignItems: 'center', gap: 3 }}>
          <Icon name={icon} size={13} color={c.muted} /><Txt small bold>{short(n)}</Txt>
        </View>
      ))}
    </Row>
  )
}

/** Point de couleur de la plateforme. */
export function PlatformDot({ platform }: { platform: Platform }) {
  const { c } = useTheme()
  return <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c[platform] }} />
}

/** Une vidéo en liste (Vidéos, Stats). */
export function VideoRow({ v, onPress, rank }: { v: Video; onPress?: () => void; rank?: number }) {
  const { c } = useTheme()
  const body = (
    <>
      <Thumb uri={v.thumbnail_url} w={56} h={76} />
      <View style={{ flex: 1, gap: 4 }}>
        <Txt bold numberOfLines={2}>{rank ? `#${rank} ` : ''}{v.title || t('Sans titre')}</Txt>
        <Row gap={6}>
          <PlatformDot platform={v.platform} />
          <Txt small muted numberOfLines={1} style={{ flexShrink: 1 }}>{v.account_name}</Txt>
          <Txt small muted>· {v.published_at ? fmtDate(v.published_at) : '—'}</Txt>
        </Row>
        <Metrics v={v} />
      </View>
      {onPress ? <Icon name="right" size={18} color={c.faint} /> : null}
    </>
  )
  const style = { flexDirection: 'row' as const, alignItems: 'flex-start' as const, gap: space.md, paddingVertical: space.md }
  if (!onPress) return <View style={style}>{body}</View>
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={`${v.title || t('Sans titre')}, ${v.account_name || ''}, ${t(viewsCount(v.platform), { n: short(v.views) })}`}

      style={({ pressed }) => [style, { opacity: pressed ? 0.6 : 1 }]}>
      {body}
    </Pressable>
  )
}

