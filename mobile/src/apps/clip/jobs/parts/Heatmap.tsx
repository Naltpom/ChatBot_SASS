// Courbe « moments les plus revus » de YouTube, avec les clips en bandes touchables.
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import Svg, { Circle, Path } from 'react-native-svg'
import { fmtTime, heatmapPath } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Row, Txt } from '../../../../ui/kit'
import { GROUP_HEX, radius, useTheme } from '../../../../ui/theme'
import type { HeatmapProps } from '../contracts'
import { heatBands, heatDuration, heatPeaks } from './parts-logic'

const BAND_HIT = 12

export function Heatmap({ source, duration, clips = [], onClipPress, height = 70 }: HeatmapProps) {
  const { c } = useTheme()
  const [w, setW] = useState(0)
  const hm = source?.heatmap || []
  const dur = heatDuration(source, duration)
  if (!dur || (!hm.length && !clips.length)) return null
  const bands = heatBands(clips, dur, w)
  const caption = hm.length ? t('Moments les plus revus') : t('Clips dans la vidéo')
  return (
    <View style={{ gap: 4 }}>
      <View onLayout={e => setW(Math.round(e.nativeEvent.layout.width))}
        accessibilityLabel={hm.length ? t('Courbe des moments les plus revus de la vidéo') : t('Position des clips dans la vidéo')}
        style={{ height, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
        {bands.map((b, i) => {
          const clip = clips[i]
          return (
            <Pressable key={b.id} disabled={!onClipPress} onPress={() => onClipPress?.(b.id)} hitSlop={{ left: BAND_HIT, right: BAND_HIT }}
              accessibilityRole={onClipPress ? 'button' : undefined}
              accessibilityLabel={`${clip.title} (${fmtTime(clip.start)}–${fmtTime(clip.end)})`}
              style={{ position: 'absolute', top: 0, bottom: 0, left: b.x, width: b.w, backgroundColor: `${GROUP_HEX.amber}52` }} />
          )
        })}
        {w > 0 ? (
          <Svg width={w} height={height} style={{ position: 'absolute', left: 0, top: 0 }} pointerEvents="none">
            {hm.length > 0 ? <Path d={heatmapPath(hm, dur, w, height)} fill={`${c.primary}66`} stroke={c.primary} strokeWidth={1.5} /> : null}
            {heatPeaks(source?.peaks, dur, w, height).map(p =>
              <Circle key={p.t} cx={p.x} cy={p.y} r={3.5} fill={c.surface} stroke={c.primary} strokeWidth={2} />)}
          </Svg>
        ) : null}
      </View>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt size={12} muted>0:00</Txt>
        <Txt size={12} muted numberOfLines={1} style={{ flexShrink: 1 }}>
          {clips.length > 0 ? t('{caption} · bandes = clips', { caption }) : caption}
        </Txt>
        <Txt size={12} muted>{fmtTime(dur)}</Txt>
      </Row>
    </View>
  )
}
