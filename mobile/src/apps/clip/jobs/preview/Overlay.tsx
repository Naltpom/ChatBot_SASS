// Couche native posée sur l'aperçu en mode clip : accroche, sous-titres karaoké, zones couvertes par les applis et voile
// d'un clip validé. Tailles en parts de la largeur de l'aperçu, comme sur le site.
import { ActivityIndicator, StyleSheet, Text, View, type TextStyle } from 'react-native'
import Svg, { Rect } from 'react-native-svg'
import { SAFE_ZONES, type Clip, type Platform9x16, type Style, type Word } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import type { Placement } from '../contracts'
import { overlayContent } from './bridge-logic.ts'

const CAPTION_SIZE: Record<Style, number> = { karaoke: 0.06, pop: 0.078, sobre: 0.045 }
const ACTIVE_COLOR: Record<Style, string | null> = { karaoke: '#FFD400', pop: '#7CFF6B', sobre: null }
const HOOK_SIZE = 0.046
const ZONE_COLOR: Record<Platform9x16, string> = { tiktok: 'rgb(255,60,60)', reels: 'rgb(200,90,255)', shorts: 'rgb(255,170,0)' }
const OUTLINE: TextStyle = { textShadowColor: '#000', textShadowOffset: { width: 0, height: 2 }, textShadowRadius: 2 }

interface OverlayProps {
  clip: Clip; words: Word[]; time: number; placement: Placement; safe: Platform9x16[]; width: number; height: number
}

function Zones({ safe, width, height }: Pick<OverlayProps, 'safe' | 'width' | 'height'>) {
  return (
    <Svg width={width} height={height} style={StyleSheet.absoluteFill}>
      {safe.flatMap(p => SAFE_ZONES[p].zones.map((z, i) => (
        <Rect key={`${p}${i}`} x={z.x * width} y={z.y * height} width={z.w * width} height={z.h * height}
          fill={ZONE_COLOR[p]} fillOpacity={0.16} stroke={ZONE_COLOR[p]} strokeOpacity={0.7} strokeWidth={1} strokeDasharray="4 3" />
      )))}
    </Svg>
  )
}

export function Overlay(p: OverlayProps) {
  const { width, height } = p
  const o = overlayContent(p.clip, p.words, p.time, p.placement)
  const size = CAPTION_SIZE[o.style] * width
  const active = ACTIVE_COLOR[o.style]
  const sobre = o.style === 'sobre'
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {p.safe.length > 0 && width > 0 ? <Zones safe={p.safe} width={width} height={height} /> : null}
      {o.hook ? (
        <View style={{ position: 'absolute', top: o.hookTop * height, left: 0, right: 0, alignItems: 'center' }}>
          <Text style={{ maxWidth: width * 0.85, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 6, overflow: 'hidden',
            backgroundColor: '#fff', color: '#111', fontWeight: '800', fontSize: HOOK_SIZE * width, lineHeight: HOOK_SIZE * width * 1.15,
            textAlign: 'center' }}>{o.hook}</Text>
        </View>
      ) : null}
      {o.caption ? (
        <Text style={[{ position: 'absolute', bottom: (1 - o.subBottom) * height, left: o.side * width, right: o.side * width,
          textAlign: 'center', color: '#fff', fontWeight: '900', fontSize: size, lineHeight: size * 1.1 }, sobre ? null : OUTLINE]}>
          {o.caption.words.map((w, i) => (
            <Text key={i} style={[i === o.caption?.active && active ? { color: active } : null,
              sobre ? { backgroundColor: 'rgba(0,0,0,0.55)' } : null]}>{`${w} `}</Text>
          ))}
        </Text>
      ) : null}
      {o.locked ? (
        <View style={{ position: 'absolute', left: 10, right: 10, bottom: 10, flexDirection: 'row', alignItems: 'center', gap: 8,
          paddingHorizontal: 12, paddingVertical: 8, borderRadius: 12, backgroundColor: 'rgba(0,0,0,0.7)' }}>
          <ActivityIndicator size="small" color="#fff" />
          <Text style={{ color: '#fff', fontSize: 13, fontWeight: '600', flexShrink: 1 }}>
            {o.locked === 'running' ? t('Création du clip…') : t('Validé : en file')}
          </Text>
        </View>
      ) : null}
    </View>
  )
}
