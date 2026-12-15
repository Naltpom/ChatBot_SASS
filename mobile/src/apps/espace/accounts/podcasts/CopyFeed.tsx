// Adresse publique du flux d'une émission, avec un bouton qui la copie (à coller sur chaque plateforme).
import * as Clipboard from 'expo-clipboard'
import * as Haptics from 'expo-haptics'
import { useEffect, useRef, useState } from 'react'
import { AccessibilityInfo, View } from 'react-native'
import { feedUrl, type PodcastShow } from '../../../../core/apps/content/composer/podcast.ts'
import { API_URL } from '../../../../lib/http'
import { t } from '../../../../lib/i18n'
import { Button, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'

const COPIED_MS = 2000

export function CopyFeed({ show }: { show: Pick<PodcastShow, 'feed_url' | 'slug'> }) {
  const { c } = useTheme()
  const [copied, setCopied] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])
  const url = show.feed_url || feedUrl(API_URL, show.slug)
  const copy = async () => {
    try {
      await Clipboard.setStringAsync(url)
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {})
      AccessibilityInfo.announceForAccessibility(t('Adresse copiée'))
      setCopied(true)
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopied(false), COPIED_MS)
    } catch { /* presse-papiers indisponible : l'adresse reste sélectionnable */ }
  }
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ minHeight: 44, borderRadius: radius.md, backgroundColor: c.surface2, justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 6 }}>
        <Txt small selectable numberOfLines={2} accessibilityRole="text">{url}</Txt>
      </View>
      <Button small icon={copied ? 'check' : 'copy'} onPress={copy}
        title={copied ? t('Adresse copiée') : t('Copier l’adresse du flux')} accessibilityLabel={t('Copier l’adresse du flux')} />
    </View>
  )
}
