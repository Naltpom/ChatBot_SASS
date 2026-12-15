// Couche posée sur l'aperçu dans l'onglet Montage. Sur la source : cadre du rendu à l'instant lu (en pointillés s'il
// n'est qu'indicatif), fixe à glisser, cible à toucher, zones prises des calques, tracés (rectangle, main levée) et
// éléments repérés ; en vue « Clip créé », cadre et zones vraiment prises, sans réglage. Sur le rendu : place du calque
// choisi.
import { useLayoutEffect, useRef, useState } from 'react'
import { Pressable, View } from 'react-native'
import { GestureDetector, useCompetingGestures, usePanGesture, useTapGesture } from 'react-native-gesture-handler'
import Svg, { Polyline, Rect } from 'react-native-svg'
import { boxDrawn, drawBox, lassoLayer, newLayer, srcAspect, srcAt, trackPatch } from '../../../../core/apps/clip/editor/clip-compose.ts'
import { sourceCropBox, takenZones } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import type { Box, Candidate, Composition } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Txt } from '../../../../ui/kit'
import { useTheme } from '../../../../ui/theme'
import { clipError, trackZone } from '../../api'
import type { MontageOverlayProps, MontageProps } from '../contracts'
import { BoxHandles } from './BoxHandles'
import {
  EMPTY_COMPOSITION, addLayer, boxPx, candidateLayer, cropXAt, movedSrc, patchLayer, placedDst, replaceLayer, targetAt, toFrac,
  type Area,
} from './gesture-logic'

const TARGET_DOT = 22
const DIM = 'rgba(0,0,0,0.45)'

/** Élément repéré → calque suivi, montré seulement quand il est là. Le suivi s'applique au clip encore ouvert. */
export function usePickCandidate(p: MontageProps, onError: (msg: string) => void) {
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  return async (c: Candidate) => {
    const s = latest.current
    const clip = s.clip
    const comp = clip.composition || EMPTY_COMPOSITION
    const l = candidateLayer(c, s.ratio, comp.layers.length + 1)
    s.update({ composition: addLayer(comp, l), layout: 'compose' })
    s.setLayer(l.id); s.setCandidates([])
    s.setNote(t('{label} ajouté : suivi en cours…', { label: c.label }))
    try {
      const r = await trackZone(s.job.id, { t: c.t, box: c.box, start: clip.start, end: clip.end })
      const now = latest.current
      const cur = now.clip.id === clip.id ? now.clip.composition : null
      if (!cur || !cur.layers.some(x => x.id === l.id)) return
      if (!r.points.length) { now.setNote(t('{label} ajouté (zone fixe : le suivi n’a rien trouvé).', { label: c.label })); return }
      const [patch, msg] = trackPatch(l, r, c.t, c.box, clip)
      now.update({ composition: patchLayer(cur, l.id, patch) })
      now.setNote(t(msg))
    } catch (e) { onError(clipError(e)) }
  }
}

export function MontageOverlay(p: MontageOverlayProps) {
  const img = p.frame.image
  const area: Area = { w: img.w, h: img.h }
  const composing = p.clip.layout === 'compose'
  let content = null
  if (p.mode === 'source') content = composing ? <SourceLayers p={p} area={area} /> : <SourceFrame p={p} area={area} />
  else if (composing) content = <PlaceBox p={p} area={area} />
  if (!content) return null
  return (
    <View pointerEvents="box-none" style={{ position: 'absolute', left: img.x, top: img.y, width: img.w, height: img.h }}>
      {content}
    </View>
  )
}

const editableOf = (p: MontageProps) => !p.readOnly && !p.locked && !p.rendered

function Hint({ text }: { text: string }) {
  return (
    <View pointerEvents="none" style={{ position: 'absolute', top: 6, left: 6, right: 6, alignItems: 'center', zIndex: 10 }}>
      <View style={{ backgroundColor: 'rgba(0,0,0,0.6)', borderRadius: 8, paddingHorizontal: 8, paddingVertical: 3 }}>
        <Txt size={12} color="#ffffff" center>{text}</Txt>
      </View>
    </View>
  )
}

/** Cadrage sans calques : cadre 9:16 (Fixe : il suit le doigt) ou cible (Cible : un toucher la pose). */
function SourceFrame({ p, area }: { p: MontageOverlayProps; area: Area }) {
  const { c } = useTheme()
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const editable = editableOf(p)
  const fixed = p.clip.layout === 'fixed', track = p.clip.layout === 'track'
  const setCrop = (x: number, y: number) => latest.current.update({ crop_x: cropXAt(toFrac(x, y, area)[0]) })
  const drag = usePanGesture({
    enabled: editable && fixed, runOnJS: true, minDistance: 0,
    onBegin: e => { latest.current.setDragging(true); setCrop(e.x, e.y) },
    onUpdate: e => setCrop(e.x, e.y),
    onFinalize: () => latest.current.setDragging(false),
  })
  const tap = useTapGesture({
    enabled: editable && track, runOnJS: true,
    onDeactivate: e => {
      if (e.canceled) return
      const [x, y] = toFrac(e.x, e.y, area)
      latest.current.update({ target: targetAt(latest.current.t, x, y) })
    },
  })
  const gesture = useCompetingGestures(drag, tap)
  const shown = sourceCropBox(p.clip, p.t, p.ratio)
  const crop = shown ? boxPx(shown.box, area) : null
  const target = track ? p.clip.target : undefined
  return (
    <GestureDetector gesture={gesture}>
      <View style={{ position: 'absolute', left: 0, top: 0, width: area.w, height: area.h }}>
        {shown && crop ? (
          <>
            <View pointerEvents="none" style={{ position: 'absolute', left: 0, top: 0, width: crop.left, height: area.h, backgroundColor: DIM }} />
            <View pointerEvents="none" style={{ position: 'absolute', left: crop.left + crop.width, top: 0, right: 0, height: area.h, backgroundColor: DIM }} />
            <View pointerEvents="none" style={{
              position: 'absolute', ...crop, borderWidth: 2, borderColor: fixed && editable ? c.primary : '#ffffff',
              borderStyle: shown.real ? 'solid' : 'dashed',
            }} />
          </>
        ) : null}
        {target ? (
          <View pointerEvents="none" accessibilityLabel={t('Cible')} style={{
            position: 'absolute', left: target.x * area.w - TARGET_DOT / 2, top: target.y * area.h - TARGET_DOT / 2, width: TARGET_DOT,
            height: TARGET_DOT, borderRadius: TARGET_DOT / 2, borderWidth: 3, borderColor: c.primary, backgroundColor: 'rgba(255,255,255,0.35)',
          }} />
        ) : null}
        {editable && track && !target ? <Hint text={t('Touchez la personne ou l’objet à suivre')} /> : null}
        {editable && fixed ? <Hint text={t('Faites glisser le cadre')} /> : null}
      </View>
    </GestureDetector>
  )
}

/** Calques sur la source : zones prises, tracé d'une nouvelle zone, éléments repérés. */
function SourceLayers({ p, area }: { p: MontageOverlayProps; area: Area }) {
  if (p.rendered) return <TakenLayers p={p} area={area} />
  return <EditableLayers p={p} area={area} />
}

/** Vue « Clip créé » : zone que chaque calque prend à l'instant lu, zoom et suivi compris, sans réglage. */
function TakenLayers({ p, area }: { p: MontageOverlayProps; area: Area }) {
  return takenZones(p.clip, p.t, p.ratio).map(z => (
    <BoxHandles key={z.id} box={z.box} area={area} label={z.name} shape={z.shape} tone="src" selected={z.id === p.layer}
      disabled onSelect={() => {}} onChange={() => {}} onDragging={() => {}} />
  ))
}

function EditableLayers({ p, area }: { p: MontageOverlayProps; area: Area }) {
  const editable = editableOf(p)
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const pick = usePickCandidate(p, msg => latest.current.setNote(msg))
  const comp = p.clip.composition
  const setComp = (next: Composition) => latest.current.update({ composition: next, layout: 'compose' })
  const changeSrc = (id: string, box: Box) => {
    const cur = latest.current.clip.composition
    const l = cur?.layers.find(x => x.id === id)
    if (cur && l) setComp(replaceLayer(cur, movedSrc(l, box, latest.current.t)))
  }
  return (
    <>
      {comp?.layers.map(l => (
        <BoxHandles key={l.id} box={srcAt(l, p.t)} area={area} label={l.name} shape={l.shape} aspect={srcAspect(l.dst, p.ratio)} tone="src"
          selected={l.id === p.layer} disabled={!editable || p.tool !== 'none'} onSelect={() => p.setLayer(l.id)}
          onChange={b => changeSrc(l.id, b)} onDragging={p.setDragging} />
      ))}
      {p.tool === 'none' ? p.candidates.map((c, i) => <CandidateBox key={`${c.kind}${i}`} c={c} area={area} disabled={!editable} onPick={pick} />) : null}
      {editable && p.tool !== 'none' ? <DrawSurface p={p} area={area} onLayer={setComp} /> : null}
    </>
  )
}

function CandidateBox({ c, area, disabled, onPick }: { c: Candidate; area: Area; disabled: boolean; onPick(c: Candidate): void }) {
  const { c: col } = useTheme()
  const color = c.kind === 'face' ? col.primary : c.kind === 'person' ? col.ok : col.warn
  return (
    <Pressable disabled={disabled} onPress={() => onPick(c)} accessibilityRole="button" accessibilityLabel={c.label}
      style={{ position: 'absolute', ...boxPx(c.box, area), borderWidth: 2, borderStyle: 'dashed', borderColor: color, zIndex: 4 }}>
      <View style={{ alignSelf: 'flex-start', backgroundColor: color, paddingHorizontal: 4, borderBottomRightRadius: 4 }}>
        <Txt size={11} color="#ffffff" numberOfLines={1}>{c.label}</Txt>
      </View>
    </Pressable>
  )
}

/** Tracé d'une nouvelle zone : rectangle d'un coin à l'autre, ou contour à main levée. */
function DrawSurface({ p, area, onLayer }: { p: MontageOverlayProps; area: Area; onLayer(c: Composition): void }) {
  const { c } = useTheme()
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const origin = useRef<[number, number]>([0, 0])
  const points = useRef<[number, number][]>([])
  const [draft, setDraft] = useState<Box | null>(null)
  const [lasso, setLasso] = useState<[number, number][] | null>(null)
  const lassoMode = p.tool === 'lasso'

  const finish = (end: [number, number]) => {
    const s = latest.current
    const comp = s.clip.composition
    const n = (comp?.layers.length ?? 0) + 1
    if (s.tool === 'lasso') {
      const l = lassoLayer(points.current, s.ratio, n)
      s.setTool('none')
      if (!l) { s.setNote(t('Détourage trop petit : entourez l’élément d’un trait continu.')); return }
      onLayer(addLayer(comp, l)); s.setLayer(l.id)
      return
    }
    const b = drawBox(origin.current[0], origin.current[1], end[0], end[1])
    if (!boxDrawn(b)) return
    const l = newLayer(b, s.ratio, n)
    onLayer(addLayer(comp, l)); s.setLayer(l.id); s.setTool('none')
  }
  const pan = usePanGesture({
    runOnJS: true, minDistance: 0,
    onBegin: e => {
      latest.current.setDragging(true)
      origin.current = toFrac(e.x, e.y, area)
      points.current = [origin.current]
    },
    onUpdate: e => {
      const pt = toFrac(e.x, e.y, area)
      if (latest.current.tool === 'lasso') { points.current.push(pt); setLasso([...points.current]) }
      else setDraft(drawBox(origin.current[0], origin.current[1], pt[0], pt[1]))
    },
    onDeactivate: e => { if (!e.canceled) finish(toFrac(e.x, e.y, area)) },
    onFinalize: () => { latest.current.setDragging(false); setDraft(null); setLasso(null) },
  })
  return (
    <GestureDetector gesture={pan}>
      <View style={{ position: 'absolute', left: 0, top: 0, width: area.w, height: area.h, zIndex: 6 }}>
        <Svg width={area.w} height={area.h} pointerEvents="none">
          {draft ? <Rect {...rectProps(draft, area)} stroke={c.primary} strokeWidth={2} strokeDasharray="6 4" fill="rgba(255,255,255,0.12)" /> : null}
          {lasso ? <Polyline points={lasso.map(([x, y]) => `${x * area.w},${y * area.h}`).join(' ')} stroke={c.primary} strokeWidth={3} fill="none" /> : null}
        </Svg>
        <Hint text={lassoMode ? t('Entourez l’élément d’un trait continu') : t('Tracez la zone à prendre')} />
      </View>
    </GestureDetector>
  )
}

const rectProps = (b: Box, area: Area) => {
  const r = boxPx(b, area)
  return { x: r.left, y: r.top, width: r.width, height: r.height }
}

/** Sur le rendu 9:16 : place du calque choisi, déplaçable et agrandissable. */
function PlaceBox({ p, area }: { p: MontageOverlayProps; area: Area }) {
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const layer = p.clip.composition?.layers.find(l => l.id === p.layer)
  if (!layer || !editableOf(p)) return null
  const change = (box: Box) => {
    const s = latest.current
    const cur = s.clip.composition
    const l = cur?.layers.find(x => x.id === layer.id)
    if (cur && l) s.update({ composition: replaceLayer(cur, placedDst(l, box, s.ratio)), layout: 'compose' })
  }
  return (
    <BoxHandles box={layer.dst} area={area} label={t('Place')} shape={layer.shape} tone="dst" selected
      onSelect={() => {}} onChange={change} onDragging={p.setDragging} />
  )
}
