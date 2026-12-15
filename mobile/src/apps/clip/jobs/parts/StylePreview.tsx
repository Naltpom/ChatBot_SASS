// Aperçu d'un style de sous-titres sur une image neutre (mêmes couleurs que le rendu).
import { Text, View, type TextStyle } from 'react-native'
import { t } from '../../../../lib/i18n'
import { radius } from '../../../../ui/theme'
import type { StylePreviewProps } from '../contracts'

const HIGHLIGHT = { karaoke: '#FFD400', pop: '#7CFF6B' } as const
const outline: TextStyle = { textShadowColor: '#000', textShadowOffset: { width: 0, height: 2 }, textShadowRadius: 3 }

export function StylePreview({ style }: StylePreviewProps) {
  const base: TextStyle = { color: '#fff', fontWeight: '900', letterSpacing: 0.2 }
  return (
    <View accessible={false} importantForAccessibility="no-hide-descendants"
      style={{ height: 64, borderRadius: radius.sm, backgroundColor: '#26313f', alignItems: 'center', justifyContent: 'center' }}>
      {style === 'sobre'
        ? <Text maxFontSizeMultiplier={1} style={[base, { fontSize: 16, fontWeight: '800', backgroundColor: 'rgba(0,0,0,0.55)', paddingHorizontal: 10,
            paddingVertical: 4, borderRadius: 8, overflow: 'hidden' }]}>{t('On va voir ça ensemble')}</Text>
        : <Text maxFontSizeMultiplier={1} style={[base, outline, { fontSize: style === 'pop' ? 28 : 22 }]}>
            {t('ON')} <Text style={{ color: HIGHLIGHT[style], fontSize: style === 'pop' ? 35 : 25 }}>{t('VA')}</Text>
            {style === 'karaoke' ? ` ${t('VOIR')}` : ''}
          </Text>}
    </View>
  )
}
