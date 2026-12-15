// Curseur sans module natif : piste touchée ou glissée (gesture-handler), réglable aussi par les gestes d'accessibilité.
// `onChange` suit le doigt ; `onRelease` reçoit la valeur au relâché (enregistrement).
import { useLayoutEffect, useRef, useState } from 'react'
import { View, type AccessibilityActionEvent } from 'react-native'
import { GestureDetector, useCompetingGestures, usePanGesture, useTapGesture } from 'react-native-gesture-handler'
import { useTheme } from '../../../../ui/theme'
import type { SliderProps } from '../contracts'
import { sliderFraction, sliderValue, snapValue } from './parts-logic'

const TRACK_H = 4
const THUMB = 22
const HEIGHT = 44

export function Slider({ value, min, max, step, onChange, onRelease, disabled, label }: SliderProps) {
  const { c } = useTheme()
  const [width, setWidth] = useState(0)
  const last = useRef(value)
  useLayoutEffect(() => { last.current = value })
  const at = (x: number) => {
    const v = sliderValue(x - THUMB / 2, width - THUMB, min, max, step)
    if (v !== last.current) { last.current = v; onChange(v) }
    return v
  }
  const pan = usePanGesture({
    enabled: !disabled, runOnJS: true, activeOffsetX: [-4, 4], failOffsetY: [-12, 12],
    onActivate: e => { at(e.x) },
    onUpdate: e => { at(e.x) },
    onDeactivate: e => { if (!e.canceled) onRelease?.(at(e.x)) },
  })
  const tap = useTapGesture({
    enabled: !disabled, runOnJS: true,
    onDeactivate: e => { if (!e.canceled) onRelease?.(at(e.x)) },
  })
  const gesture = useCompetingGestures(pan, tap)
  const nudge = (e: AccessibilityActionEvent) => {
    const dir = e.nativeEvent.actionName === 'increment' ? 1 : e.nativeEvent.actionName === 'decrement' ? -1 : 0
    if (!dir || disabled) return
    const v = snapValue(value + dir * step, min, max, step)
    onChange(v)
    onRelease?.(v)
  }
  const left = sliderFraction(value, min, max) * Math.max(0, width - THUMB)
  return (
    <GestureDetector gesture={gesture}>
      <View onLayout={e => setWidth(e.nativeEvent.layout.width)} accessible accessibilityRole="adjustable" accessibilityLabel={label}
        accessibilityValue={Number.isInteger(step) ? { min, max, now: value } : { text: String(value) }} accessibilityState={{ disabled: !!disabled }}
        accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]} onAccessibilityAction={nudge}
        style={{ height: HEIGHT, justifyContent: 'center', opacity: disabled ? 0.45 : 1 }}>
        <View style={{ marginHorizontal: THUMB / 2, height: TRACK_H, borderRadius: TRACK_H / 2, backgroundColor: c.surface3 }}>
          <View style={{ width: left, height: TRACK_H, borderRadius: TRACK_H / 2, backgroundColor: c.primary }} />
        </View>
        <View style={{ position: 'absolute', left, width: THUMB, height: THUMB, borderRadius: THUMB / 2, backgroundColor: c.surface,
          borderWidth: 2, borderColor: c.primary }} />
      </View>
    </GestureDetector>
  )
}
