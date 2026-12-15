// Détail du clip choisi : ±20 s autour, mots du transcript, zone gardée et ses deux poignées, coupes du dérush (appliquées
// en plein, les autres en clair), boutons à la seconde.
// Pendant un glissé, la fenêtre reste celle du toucher : sinon elle suivrait les bornes et la poignée fuirait le doigt.
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { View } from 'react-native'
import { GestureDetector, useCompetingGestures, usePanGesture, useTapGesture } from 'react-native-gesture-handler'
import { DETAIL_PAD, clampBounds, dragBounds, pxToTime, visibleWords } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { isDerushOn } from '../../../../core/apps/clip/editor/clip-derush.ts'
import { snapTime, type Clip, type Word } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Button, Row, Txt } from '../../../../ui/kit'
import { radius, useTheme } from '../../../../ui/theme'
import { cutBoxes } from './derush-logic'

const HEIGHT = 64
const WORDS_H = 22
/** Demi-largeur de la zone tactile d'une poignée (28 px). */
const HIT = 14
const WORD_GAP = 44
const SNAP_S = 0.4
const GRIP = 8

type Edge = 'start' | 'end'

export interface DetailProps {
  clip: Clip; words: Word[]; t: number; duration: number; editable: boolean
  onSeek(t: number): void; onBounds(start: number, end: number): void; onDragging(active: boolean): void
}

export function Detail(p: DetailProps) {
  const { c } = useTheme()
  const [width, setWidth] = useState(0)
  const [frozen, setFrozen] = useState<[number, number] | null>(null)
  const from = frozen ? frozen[0] : Math.max(0, p.clip.start - DETAIL_PAD)
  const to = frozen ? frozen[1] : p.duration ? Math.min(p.duration, p.clip.end + DETAIL_PAD) : p.clip.end + DETAIL_PAD
  const span = to - from || 1
  const latest = useRef({ p, width, from, span })
  useLayoutEffect(() => { latest.current = { p, width, from, span } })
  const drag = useRef<{ kind: Edge; s0: number; e0: number; span: number; last: [number, number]; moved: boolean } | null>(null)

  const toX = (v: number) => (v - from) / span * width
  const shown = useMemo(() => width > 0 ? visibleWords(p.words, from, to, width, WORD_GAP) : [], [p.words, from, to, width])

  const edgeAt = (x: number): Edge | null => {
    const { p: q, width: w, from: f, span: sp } = latest.current
    if (!q.editable || !w) return null
    const ds = Math.abs(x - (q.clip.start - f) / sp * w), de = Math.abs(x - (q.clip.end - f) / sp * w)
    if (Math.min(ds, de) > HIT) return null
    return de < ds ? 'end' : 'start'
  }

  const pan = usePanGesture({
    runOnJS: true, activeOffsetX: [-4, 4], failOffsetY: [-12, 12],
    onBegin: e => {
      const kind = edgeAt(e.x)
      if (!kind) return
      const { p: q, from: f, span: sp } = latest.current
      drag.current = { kind, s0: q.clip.start, e0: q.clip.end, span: sp, last: [q.clip.start, q.clip.end], moved: false }
      setFrozen([f, f + sp])
      q.onDragging(true)
    },
    onUpdate: e => {
      const d = drag.current
      if (!d) return
      const { p: q, width: w } = latest.current
      d.last = dragBounds(d.kind, d.s0, d.e0, pxToTime(e.translationX, w, d.span), q.duration)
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
      setFrozen(null)
      latest.current.p.onDragging(false)
    },
  })
  const tap = useTapGesture({
    runOnJS: true,
    onDeactivate: e => {
      if (e.canceled) return
      const { p: q, width: w, from: f, span: sp } = latest.current
      if (!w) return
      const at = f + pxToTime(e.x, w, sp)
      q.onSeek(Math.max(0, q.duration ? Math.min(q.duration, at) : at))
    },
  })
  const gesture = useCompetingGestures(pan, tap)

  const step = (kind: Edge, d: number) => {
    const [a, b] = dragBounds(kind, p.clip.start, p.clip.end, d, p.duration)
    p.onBounds(a, b)
  }
  const xs = toX(p.clip.start), xe = toX(p.clip.end)
  const head = p.t >= from && p.t <= to ? toX(p.t) : null
  const off = !p.editable
  const cuts = cutBoxes(p.clip.cuts, from, to, width)
  const applied = isDerushOn(p.clip)
  return (
    <View style={{ gap: 6 }}>
      <GestureDetector gesture={gesture}>
        <View onLayout={e => setWidth(Math.round(e.nativeEvent.layout.width))}
          accessibilityLabel={t('Détail : {n} s avant et après le moment', { n: DETAIL_PAD })}
          style={{ height: HEIGHT, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
          {width > 0 ? (
            <>
              <View pointerEvents="none" style={{ position: 'absolute', top: WORDS_H, bottom: 0, left: xs, width: Math.max(2, xe - xs),
                backgroundColor: `${c.primary}2E`, borderTopWidth: 2, borderBottomWidth: 2, borderColor: c.primary }} />
              {cuts.map(b => (
                <View key={`cut${b.index}`} pointerEvents="none" style={{ position: 'absolute', top: WORDS_H + 2, bottom: 2, left: b.x, width: b.w,
                  backgroundColor: b.active && applied ? `${c.danger}B3` : `${c.danger}33` }} />
              ))}
              {shown.map(([w, s]) => (
                <View key={`${s}-${w}`} pointerEvents="none" style={{ position: 'absolute', top: 3, left: toX(s), maxWidth: WORD_GAP - 2 }}>
                  <Txt size={11} muted numberOfLines={1}>{w}</Txt>
                </View>
              ))}
              {[xs, xe].map((x, i) => (
                <View key={i} pointerEvents="none" style={{ position: 'absolute', top: WORDS_H, bottom: 0, left: x - 1, width: 2,
                  backgroundColor: off ? c.muted : c.primary }}>
                  {off ? null : (
                    <View style={{ position: 'absolute', top: (HEIGHT - WORDS_H) / 2 - 12, left: 1 - GRIP / 2, width: GRIP, height: 24,
                      borderRadius: GRIP / 2, backgroundColor: c.primary, borderWidth: 1.5, borderColor: c.surface }} />
                  )}
                </View>
              ))}
              {head != null ? (
                <View pointerEvents="none" style={{ position: 'absolute', top: 0, bottom: 0, left: head - 1, width: 2, backgroundColor: c.text }} />
              ) : null}
            </>
          ) : null}
        </View>
      </GestureDetector>
      <Row wrap style={{ alignItems: 'center', justifyContent: 'space-between' }}>
        <Row style={{ alignItems: 'center' }}>
          <Txt size={12} muted>{t('Début')}</Txt>
          <Button small title="−1 s" disabled={off} onPress={() => step('start', -1)} accessibilityLabel={t('Début une seconde plus tôt')} />
          <Button small title="+1 s" disabled={off} onPress={() => step('start', 1)} accessibilityLabel={t('Début une seconde plus tard')} />
        </Row>
        <Row style={{ alignItems: 'center' }}>
          <Txt size={12} muted>{t('Fin')}</Txt>
          <Button small title="−1 s" disabled={off} onPress={() => step('end', -1)} accessibilityLabel={t('Fin une seconde plus tôt')} />
          <Button small title="+1 s" disabled={off} onPress={() => step('end', 1)} accessibilityLabel={t('Fin une seconde plus tard')} />
        </Row>
      </Row>
    </View>
  )
}
