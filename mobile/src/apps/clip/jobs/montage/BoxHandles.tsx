// Cadre posé sur l'image de l'aperçu : un toucher le choisit ; choisi, il se déplace par le milieu et s'agrandit par son
// coin bas droit. Valeurs en parts de l'image (`area`).
import { useLayoutEffect, useRef } from 'react'
import { View } from 'react-native'
import { GestureDetector, useCompetingGestures, usePanGesture, useTapGesture } from 'react-native-gesture-handler'
import Svg, { Ellipse, Rect } from 'react-native-svg'
import { moveBox, resizeBox } from '../../../../core/apps/clip/editor/clip-compose.ts'
import type { Box, Shape } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Txt } from '../../../../ui/kit'
import { useTheme } from '../../../../ui/theme'
import { boxPx, deltaFrac, type Area } from './gesture-logic'

const CORNER = 28
const STROKE = 2

export interface BoxHandlesProps {
  box: Box; area: Area; label: string; selected: boolean; shape?: Shape
  /** Largeur / hauteur (en parts) gardée quand on agrandit par le coin. */
  aspect?: number
  tone: 'src' | 'dst'; disabled?: boolean
  onSelect(): void; onChange(b: Box): void; onDragging(active: boolean): void
}

export function BoxHandles(p: BoxHandlesProps) {
  const { c } = useTheme()
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const start = useRef(p.box)
  const live = !p.disabled && p.selected
  const color = p.tone === 'src' ? c.primary : '#ffffff'

  const begin = () => { start.current = latest.current.box; latest.current.onDragging(true) }
  const end = () => latest.current.onDragging(false)
  const delta = (tx: number, ty: number) => deltaFrac(tx, ty, latest.current.area)
  const move = usePanGesture({
    enabled: live, runOnJS: true, minDistance: 2,
    onBegin: begin, onFinalize: end,
    onUpdate: e => { const [dx, dy] = delta(e.translationX, e.translationY); latest.current.onChange(moveBox(start.current, dx, dy)) },
  })
  const pick = useTapGesture({
    enabled: !p.disabled && !p.selected, runOnJS: true, onDeactivate: e => { if (!e.canceled) latest.current.onSelect() },
  })
  const body = useCompetingGestures(move, pick)
  const size = usePanGesture({
    enabled: live, runOnJS: true, minDistance: 0,
    onBegin: begin, onFinalize: end,
    onUpdate: e => {
      const [dx, dy] = delta(e.translationX, e.translationY)
      latest.current.onChange(resizeBox(start.current, dx, dy, latest.current.aspect))
    },
  })

  const r = boxPx(p.box, p.area)
  const w = Math.max(r.width, 1), h = Math.max(r.height, 1)
  const half = STROKE / 2
  return (
    <>
      <GestureDetector gesture={body}>
        <View accessible accessibilityRole="button" accessibilityLabel={p.label} accessibilityState={{ selected: p.selected, disabled: !!p.disabled }}
          style={{ position: 'absolute', ...r, zIndex: p.selected ? 2 : 1 }}>
          <Svg width={w} height={h} style={{ position: 'absolute', left: 0, top: 0 }} pointerEvents="none">
            {p.shape === 'circle'
              ? <Ellipse cx={w / 2} cy={h / 2} rx={Math.max(w / 2 - half, 0)} ry={Math.max(h / 2 - half, 0)} stroke={color}
                  strokeWidth={STROKE} strokeDasharray={p.selected ? undefined : '6 4'} fill={p.selected ? 'rgba(255,255,255,0.12)' : 'transparent'} />
              : <Rect x={half} y={half} width={Math.max(w - STROKE, 0)} height={Math.max(h - STROKE, 0)} rx={p.shape === 'rect' ? 0 : 6}
                  stroke={color} strokeWidth={STROKE} strokeDasharray={p.selected ? undefined : '6 4'}
                  fill={p.selected ? 'rgba(255,255,255,0.12)' : 'transparent'} />}
          </Svg>
          <View pointerEvents="none" style={{ position: 'absolute', left: 4, top: 4, backgroundColor: 'rgba(0,0,0,0.55)', borderRadius: 4, paddingHorizontal: 4 }}>
            <Txt size={11} color="#ffffff" numberOfLines={1}>{p.label}</Txt>
          </View>
        </View>
      </GestureDetector>
      {live ? (
        <GestureDetector gesture={size}>
          <View hitSlop={8} accessible accessibilityLabel={t('Agrandir')}
            style={{ position: 'absolute', left: r.left + r.width - CORNER / 2, top: r.top + r.height - CORNER / 2, width: CORNER, height: CORNER,
              borderRadius: CORNER / 2, backgroundColor: color, borderWidth: 2, borderColor: '#000000', zIndex: 3 }} />
        </GestureDetector>
      ) : null}
    </>
  )
}
