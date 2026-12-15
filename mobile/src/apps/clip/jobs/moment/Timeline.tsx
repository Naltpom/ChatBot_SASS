// Frise de toute la vidéo : courbe d'audience, clips en bandes, tête de lecture. Un seul détecteur de gestes : ce qui est
// sous le doigt (poignée ou milieu du clip choisi, autre clip, fond) décide de l'action, pour qu'un toucher sur une bande
// ne déclenche pas aussi celui du fond.
import { useLayoutEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import { GestureDetector, useCompetingGestures, usePanGesture, useTapGesture } from 'react-native-gesture-handler'
import Svg, { Path } from 'react-native-svg'
import { clampBounds, dragBounds, pxToTime } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { fmtTime, heatmapPath, snapTime, type Clip, type Word } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Row, Txt } from '../../../../ui/kit'
import { GROUP_HEX, radius, useTheme } from '../../../../ui/theme'

const HEIGHT = 56
/** Demi-largeur de la zone tactile d'une poignée et du milieu d'un clip étroit (zones de 24 px). */
const HIT = 12
/** Glissé minimal avant de déplacer ou d'étirer : un simple toucher ne décale rien. */
const DRAG_PX = 6
const SNAP_S = 0.6
const GRIP = 8

type DragKind = 'start' | 'end' | 'move'
type Zone = [number, number]
type Hit = { kind: DragKind } | { kind: 'select'; id: string } | { kind: 'seek' }

/**
 * Zones tactiles du clip choisi, en px. Large : poignées à cheval sur les bords, milieu entre elles. Étroit (vidéo longue) :
 * milieu élargi à 24 px et poignées posées de part et d'autre, sinon le clip ne pourrait plus être déplacé.
 */
function selZones(xs: number, xe: number): { start: Zone; end: Zone; move: Zone } {
  if (xe - xs >= 4 * HIT) return { start: [xs - HIT, xs + HIT], end: [xe - HIT, xe + HIT], move: [xs + HIT, xe - HIT] }
  const mid = (xs + xe) / 2, half = Math.max((xe - xs) / 2, HIT)
  return { start: [mid - half - 2 * HIT, mid - half], end: [mid + half, mid + half + 2 * HIT], move: [mid - half, mid + half] }
}
const inZone = (x: number, [a, b]: Zone) => x >= a && x <= b

export interface TimelineProps {
  duration: number; clips: Clip[]; sel: string; t: number; heatmap: [number, number, number][]; words: Word[]; editable: boolean
  onSeek(t: number): void; onSelect(id: string): void; onBounds(start: number, end: number): void; onDragging(active: boolean): void
}

export function Timeline(p: TimelineProps) {
  const { c } = useTheme()
  const [width, setWidth] = useState(0)
  const latest = useRef({ p, width })
  useLayoutEffect(() => { latest.current = { p, width } })
  const drag = useRef<{ kind: DragKind; s0: number; e0: number; last: [number, number]; moved: boolean } | null>(null)

  const hitAt = (x: number): Hit => {
    const { p: q, width: w } = latest.current
    const toX = (v: number) => v / (q.duration || 1) * w
    const chosen = q.clips.find(k => k.id === q.sel)
    if (chosen && q.editable) {
      const z = selZones(toX(chosen.start), toX(chosen.end))
      if (inZone(x, z.move)) return { kind: 'move' }
      if (inZone(x, z.start)) return { kind: 'start' }
      if (inZone(x, z.end)) return { kind: 'end' }
    }
    let best: { id: string; d: number } | null = null
    for (const k of q.clips) {
      if (k.id === q.sel) continue
      const xs = toX(k.start), xe = toX(k.end)
      if (x < xs - HIT / 2 || x > xe + HIT / 2) continue
      const d = Math.abs(x - (xs + xe) / 2)
      if (!best || d < best.d) best = { id: k.id, d }
    }
    return best ? { kind: 'select', id: best.id } : { kind: 'seek' }
  }

  const pan = usePanGesture({
    runOnJS: true, activeOffsetX: [-DRAG_PX, DRAG_PX], failOffsetY: [-12, 12],
    onBegin: e => {
      const h = hitAt(e.x)
      const q = latest.current.p
      const chosen = q.clips.find(k => k.id === q.sel)
      if (!chosen || (h.kind !== 'start' && h.kind !== 'end' && h.kind !== 'move')) return
      drag.current = { kind: h.kind, s0: chosen.start, e0: chosen.end, last: [chosen.start, chosen.end], moved: false }
      q.onDragging(true)
    },
    onUpdate: e => {
      const d = drag.current
      if (!d) return
      const { p: q, width: w } = latest.current
      d.last = dragBounds(d.kind, d.s0, d.e0, pxToTime(e.translationX, w, q.duration), q.duration)
      d.moved = true
      q.onBounds(d.last[0], d.last[1])
    },
    onDeactivate: () => {
      const d = drag.current
      if (!d?.moved) return
      const q = latest.current.p
      const s = snapTime(d.last[0], q.words, 'start', SNAP_S), e = snapTime(d.last[1], q.words, 'end', SNAP_S)
      const [a, b] = clampBounds(s, e, q.duration)
      q.onBounds(a, b)
    },
    onFinalize: () => {
      if (!drag.current) return
      drag.current = null
      latest.current.p.onDragging(false)
    },
  })
  const tap = useTapGesture({
    runOnJS: true,
    onDeactivate: e => {
      if (e.canceled) return
      const { p: q, width: w } = latest.current
      const h = hitAt(e.x)
      if (h.kind === 'select') q.onSelect(h.id)
      else if (w > 0) q.onSeek(Math.min(q.duration, Math.max(0, pxToTime(e.x, w, q.duration))))
    },
  })
  const gesture = useCompetingGestures(pan, tap)

  const dur = p.duration || 1
  const toX = (v: number) => v / dur * width
  const chosen = p.clips.find(k => k.id === p.sel)
  const zones = chosen && p.editable ? selZones(toX(chosen.start), toX(chosen.end)) : null
  const head = Math.min(width, Math.max(0, toX(p.t)))
  return (
    <View style={{ gap: 4 }}>
      <GestureDetector gesture={gesture}>
        <View onLayout={e => setWidth(Math.round(e.nativeEvent.layout.width))}
          style={{ height: HEIGHT, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
          {width > 0 && p.heatmap.length > 0 ? (
            <Svg width={width} height={HEIGHT} style={{ position: 'absolute', left: 0, top: 0 }} pointerEvents="none">
              <Path d={heatmapPath(p.heatmap, p.duration, width, HEIGHT)} fill={`${c.primary}40`} stroke={`${c.primary}99`} strokeWidth={1} />
            </Svg>
          ) : null}
          {width > 0 ? p.clips.map(k => {
            const on = k.id === p.sel
            const left = toX(k.start)
            return (
              <View key={k.id} accessible accessibilityRole="button" accessibilityState={{ selected: on }}
                accessibilityLabel={`${k.title || k.id} (${fmtTime(k.start)}–${fmtTime(k.end)})`}
                accessibilityActions={[{ name: 'activate' }]} onAccessibilityAction={() => p.onSelect(k.id)}
                style={{ position: 'absolute', top: on ? 0 : 6, bottom: on ? 0 : 6, left, width: Math.max(2, toX(k.end) - left),
                  backgroundColor: on ? `${c.primary}38` : `${GROUP_HEX.amber}52`, borderWidth: on ? 2 : 0, borderColor: c.primary,
                  borderRadius: 3 }} />
            )
          }) : null}
          {zones ? [zones.start, zones.end].map((z, i) => (
            <View key={i} pointerEvents="none" style={{ position: 'absolute', top: HEIGHT / 2 - 14, height: 28, width: GRIP,
              left: (z[0] + z[1]) / 2 - GRIP / 2, borderRadius: GRIP / 2, backgroundColor: c.primary, borderWidth: 1.5, borderColor: c.surface }} />
          )) : null}
          {width > 0 ? (
            <View pointerEvents="none" style={{ position: 'absolute', top: 0, bottom: 0, left: head - 1, width: 2, backgroundColor: c.text }} />
          ) : null}
        </View>
      </GestureDetector>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt size={12} muted numberOfLines={2} style={{ flexShrink: 1 }}>
          {p.editable ? t('Glissez le clip choisi pour le déplacer, ses poignées pour l’étirer.') : t('Touchez la frise pour aller à un instant.')}
        </Txt>
        <Txt size={12} muted>{`${fmtTime(p.t)} / ${fmtTime(p.duration)}`}</Txt>
      </Row>
    </View>
  )
}
