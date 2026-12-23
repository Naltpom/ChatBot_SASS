import { useRouter } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { View } from 'react-native'
import { newsHref, textParts } from '../../../core/socle/news.ts'
import { appRoute } from '../../../lib/assistant'
import { API_URL } from '../../../lib/http'
import { Txt } from '../../../ui/kit'
import { useTheme } from '../../../ui/theme'
import { useTone } from './tone'

/** Ouvre un lien d'une nouveauté : l'écran de l'app s'il existe, sinon le navigateur. */
export function useNewsLink(): (href: string) => void {
  const router = useRouter()
  return href => {
    const url = newsHref(href, API_URL)
    if (!url) return
    const route = appRoute(url)
    if (route) router.push(route as never)
    else WebBrowser.openBrowserAsync(url).catch(() => {})
  }
}

export function NewsText({ text, size = 16.5, bullet }: { text: string; size?: number; bullet?: string }) {
  const { c } = useTheme()
  const tone = useTone()
  const open = useNewsLink()
  const line = { lineHeight: Math.round(size * 1.52) }
  return (
    <View style={{ gap: 9 }}>
      {textParts(text).map((p, i) => (
        <View key={i} style={{ flexDirection: 'row', gap: 10 }}>
          {p.kind === 'li' ? <View style={{ width: 6, height: 6, borderRadius: 3, marginTop: line.lineHeight / 2 - 3, marginLeft: 4, backgroundColor: bullet ?? c.primary }} /> : null}
          <Txt size={size} style={[{ flex: 1 }, line]}>
            {p.spans.map(({ href, text: s, bold, color }, j) => href
              ? <Txt key={j} size={size} color={c.primary} style={[line, bold ? { fontWeight: '600' } : null]} onPress={() => open(href)}>{s}</Txt>
              : <Txt key={j} size={size} style={[line, bold || color ? { fontWeight: '600' } : null]} color={color ? tone(color) : undefined}>{s}</Txt>)}
          </Txt>
        </View>
      ))}
    </View>
  )
}
