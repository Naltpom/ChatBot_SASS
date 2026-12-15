// Fiche courte d'une vidéo : vignette, titre, chaîne, durée, vues, j'aime, licence.
import { Image } from 'expo-image'
import { View } from 'react-native'
import { fmtCount, fmtTime, isFreeLicense, licenseLabel } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Icon, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import type { SourceCardProps } from '../contracts'
import { onMediaError } from '../media'

const THUMB_W = 120

export function LicenseBadge({ license }: { license?: string | null }) {
  const l = licenseLabel(license)
  if (!l) return <Pill tone="warn">{t('Licence inconnue')}</Pill>
  return <Pill tone={isFreeLicense(license) ? 'ok' : 'muted'}>{t(l)}</Pill>
}

function Tag({ children }: { children: string }) {
  const { c } = useTheme()
  return (
    <View style={{ paddingHorizontal: 8, paddingVertical: 3, borderRadius: 999, backgroundColor: c.surface2 }}>
      <Txt size={12} muted numberOfLines={1}>{children}</Txt>
    </View>
  )
}

export function SourceCard({ source, thumb, fileName, status }: SourceCardProps) {
  const { c } = useTheme()
  const img = thumb?.uri ? thumb : source?.thumbnail ? { uri: source.thumbnail } : null
  const title = source?.title || fileName || source?.file_name || source?.url || t('Vidéo')
  const by = [source?.channel, source?.extractor && source.extractor !== 'Youtube' ? source.extractor : null].filter(Boolean).join(' · ')
  return (
    <View style={{ flexDirection: 'row', gap: space.md, alignItems: 'flex-start' }}>
      <View style={{ width: THUMB_W, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2,
        alignItems: 'center', justifyContent: 'center' }}>
        {img
          ? <Image source={img} style={{ width: '100%', height: '100%' }} contentFit="cover" accessible={false}
              onError={e => { if (thumb?.headers) onMediaError(e.error) }} />
          : <Icon name="video" size={22} color={c.muted} />}
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 6 }}>
        <Txt bold numberOfLines={2}>{title}</Txt>
        {by ? <Txt small muted numberOfLines={1}>{by}</Txt> : null}
        {source ? (
          <Row wrap gap={6}>
            {source.duration != null ? <Tag>{fmtTime(source.duration)}</Tag> : null}
            {source.views != null ? <Tag>{t('{n} vues', { n: fmtCount(source.views) })}</Tag> : null}
            {source.likes != null ? <Tag>{t('{n} j’aime', { n: fmtCount(source.likes) })}</Tag> : null}
            <LicenseBadge license={source.license} />
          </Row>
        ) : null}
        {status}
      </View>
    </View>
  )
}
