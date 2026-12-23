// Fenêtre « Une nouveauté est disponible » : montée par la racine de l'app, sur tous les écrans, tant que rien n'est lu.
// Posée dans l'arbre et non dans une Modal native : iOS n'en montre qu'une à la fois, et les feuilles de l'app en sont.
import { usePathname, useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { BackHandler, Keyboard, Pressable, ScrollView, StyleSheet } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import Animated, { FadeIn, FadeOut, SlideInDown } from 'react-native-reanimated'
import { reminderPath, reminderShown } from '../../../core/socle/news.ts'
import { t } from '../../../lib/i18n'
import { useNewsUnseen } from '../../../lib/news'
import { appPathFor } from '../../../lib/web-route'
import { Button, IconButton, Row, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { NewsTitle } from './Article'
import { NewsMediaView } from './NewsMediaView'
import { useTone } from './tone'

const isReading = (page: string) => page === '/whats-new' || page.startsWith('/news/')

export function NewsPrompt({ ready }: { ready: boolean }) {
  const { c } = useTheme()
  const insets = useSafeAreaInsets()
  const tone = useTone()
  const router = useRouter()
  const page = usePathname()
  const news = useNewsUnseen()
  const [closedOn, setClosedOn] = useState<string | null>(null)
  if (closedOn !== null && closedOn !== page) setClosedOn(null)
  // Clavier ouvert : la fenêtre attend, elle serait cachée derrière et couperait la frappe.
  const [typing, setTyping] = useState(() => Keyboard.isVisible())
  useEffect(() => {
    const on = Keyboard.addListener('keyboardDidShow', () => setTyping(true))
    const off = Keyboard.addListener('keyboardDidHide', () => setTyping(false))
    return () => { on.remove(); off.remove() }
  }, [])
  const shown = ready && !typing && reminderShown(news, page, closedOn, isReading(page))
  useEffect(() => {
    if (!shown) return
    const back = BackHandler.addEventListener('hardwareBackPress', () => { setClosedOn(page); return true })
    return () => back.remove()
  }, [shown, page])
  const e = news.latest
  if (!shown || !e) return null
  const close = () => setClosedOn(page)
  const count = news.remind ?? 0
  const many = count > 1
  return (
    <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(140)} style={[StyleSheet.absoluteFill, { justifyContent: 'flex-end', backgroundColor: c.overlay }]}>
      <Pressable style={StyleSheet.absoluteFill} onPress={close} accessibilityLabel={t('Fermer')} accessibilityRole="button" />
      <Animated.View entering={SlideInDown.duration(260)} accessibilityViewIsModal role="dialog"
        style={{ backgroundColor: c.surface, borderTopLeftRadius: 28, borderTopRightRadius: 28, padding: space.lg, paddingBottom: insets.bottom + space.lg, gap: space.md, width: '100%', maxWidth: 560, maxHeight: '92%', alignSelf: 'center' }}>
        <Row style={{ justifyContent: 'space-between' }}>
          <Txt bold style={{ flex: 1 }}>{many ? t('{n} nouveautés sont disponibles', { n: count }) : t('Une nouveauté est disponible')}</Txt>
          <IconButton icon="close" label={t('Fermer')} onPress={close} />
        </Row>
        <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ gap: space.md }} bounces={false}>
          {e.cover ? <NewsMediaView media={e.cover} crop={1.15} still /> : null}
          <NewsTitle size={29} color={tone(e.accent)}>{e.title}</NewsTitle>
          {e.lead ? <Txt muted>{e.lead}</Txt> : null}
        </ScrollView>
        <Button kind="primary" title={many ? t('Voir les nouveautés') : t('Lire l’article')} onPress={() => router.push((appPathFor(reminderPath(news)) ?? '/whats-new') as never)} />
        <Button kind="ghost" title={t('Plus tard')} onPress={close} />
      </Animated.View>
    </Animated.View>
  )
}
