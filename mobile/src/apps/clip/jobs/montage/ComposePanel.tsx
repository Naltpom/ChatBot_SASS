// Panneau du cadrage « Calques » : montage par l'IA, modèles, fond, éléments repérés, pile des calques et tracés,
// réglages du calque choisi. Chaque changement passe par `update` (enregistré seul, visible dans l'aperçu).
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import Svg, { Circle, Rect } from 'react-native-svg'
import { BGS, TEMPLATES_FALLBACK, windowOf } from '../../../../core/apps/clip/editor/clip-compose.ts'
import { fmtTime, type Composition, type Layer, type Template } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Chip, Icon, Msg, Row, Seg, Txt } from '../../../../ui/kit'
import { radius, space, useTheme, type Colors } from '../../../../ui/theme'
import { clipError, clipTemplate, detect, templates } from '../../api'
import type { MontageProps, MontageTool } from '../contracts'
import { LayerProps, Swatches } from './LayerProps'
import { usePickCandidate } from './MontageOverlay'
import { MAX_LAYERS, patchLayer, removeLayer, resultTarget, shiftLayer } from './gesture-logic'

type Busy = string | null

export function ComposePanel(p: MontageProps) {
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const [busy, setBusy] = useState<Busy>(null)
  const [err, setErr] = useState('')
  const pick = usePickCandidate(p, setErr)
  const off = p.readOnly || p.locked
  const comp = p.clip.composition
  const layers = comp?.layers || []
  const layer = layers.find(l => l.id === p.layer) || null
  const full = layers.length >= MAX_LAYERS

  const setComp = (next: Composition) => latest.current.update({ composition: next, layout: 'compose' })
  const patch = (id: string, change: Partial<Layer>) => {
    const cur = latest.current.clip.composition
    if (cur) setComp(patchLayer(cur, id, change))
  }
  const run = async (what: Busy, fn: () => Promise<void>) => {
    setBusy(what); setErr(''); p.setNote(null)
    try { await p.flush(); await fn() } catch (e) { setErr(clipError(e)) } finally { setBusy(null) }
  }
  const stillOn = (clipId: string) => resultTarget(latest.current.clip, clipId) != null
  const applyTemplate = (name: string) => run(name, async () => {
    const clipId = p.clip.id
    const r = await clipTemplate(p.job.id, clipId, name)
    if (!stillOn(clipId)) return
    setComp(r.composition)
    latest.current.setLayer(r.composition.layers.at(-1)?.id || null)
  })
  const scan = () => run('scan', async () => {
    const { clip } = p
    const inClip = p.t >= clip.start && p.t <= clip.end
    const r = await detect(p.job.id, { t: inClip ? p.t : null, start: clip.start, end: clip.end })
    if (!stillOn(clip.id)) return
    latest.current.setCandidates(r.items)
    if (!r.items.length) latest.current.setNote(t('Rien de net ne bouge dans ce moment : tracez la zone vous-même.'))
    else latest.current.setMode('source')
  })
  const setTool = (tool: MontageTool) => {
    p.setTool(p.tool === tool ? 'none' : tool)
    if (p.tool !== tool) p.setMode('source')
  }
  const move = (id: string, d: -1 | 1) => { const next = comp && shiftLayer(comp, id, d); if (next) setComp(next) }
  const remove = (id: string) => { if (comp) { setComp(removeLayer(comp, id)); p.setLayer(null) } }

  return (
    <View style={{ gap: space.md }}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      <AiCard comp={comp} disabled={off} onPress={p.openAi} />
      <Templates current={comp?.template} busy={busy} disabled={off || !!busy} onPick={applyTemplate} />
      {comp ? (
        <>
          <Background comp={comp} disabled={off} onChange={background => setComp({ ...comp, background })} />
          <View style={{ gap: space.sm }}>
            <Button small icon="eye" disabled={off || full || (!!busy && busy !== 'scan')} loading={busy === 'scan'} onPress={scan}
              title={busy === 'scan' ? t('Analyse du mouvement…') : t('Repérer ce qui bouge')} />
            {p.candidates.length ? (
              <>
                <View accessibilityLabel={t('Éléments repérés')}><Row wrap>
                  {p.candidates.map((c, i) => (
                    <Chip key={`${c.kind}${i}`} label={t('{label} · {at} · {score} %', { label: c.label, at: fmtTime(c.t - p.clip.start, true), score: Math.round(c.score * 100) })}
                      onPress={off ? undefined : () => pick(c)} />
                  ))}
                  <Button small kind="ghost" title={t('Masquer')} onPress={() => p.setCandidates([])} />
                </Row></View>
                <Txt small muted>{t('Touchez un élément (ici ou sur la source) : il devient un calque suivi, montré seulement quand il est là.')}</Txt>
              </>
            ) : null}
          </View>
          <LayerList p={p} layers={layers} disabled={off} full={full} onTool={setTool} onMove={move} onRemove={remove} />
          {layer ? <LayerProps p={p} layer={layer} disabled={off} onPatch={change => patch(layer.id, change)} onError={setErr} /> : null}
        </>
      ) : (
        <Txt small muted>{t('Choisissez un modèle (ou demandez à l’IA) pour composer l’image en calques : zones de la vidéo posées où vous voulez sur l’image verticale.')}</Txt>
      )}
      <Txt small muted>{t('Ratio de la source : {ratio} · zone prise : sur la source ; place : sur le rendu.', { ratio: p.ratio.toFixed(2) })}</Txt>
    </View>
  )
}

function AiCard({ comp, disabled, onPress }: { comp: Composition | null | undefined; disabled: boolean; onPress(): void }) {
  const { c } = useTheme()
  const byAi = comp?.by === 'claude'
  return (
    <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md }}>
      <View style={{ width: 32, height: 32, borderRadius: 16, backgroundColor: c.infoBg, alignItems: 'center', justifyContent: 'center' }}>
        <Icon name="star" size={16} color={c.primary} />
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt small bold>{byAi ? t('Montage proposé par l’IA') : t('Montage par l’IA')}</Txt>
        <Txt size={12} muted numberOfLines={2}>{byAi && comp?.reason ? comp.reason
          : t('Claude regarde le moment et place les calques (tête, jeu, élément suivi). Une consigne est possible.')}</Txt>
      </View>
      <Button small title={byAi ? t('Refaire') : t('Monter')} disabled={disabled} onPress={onPress} />
    </Card>
  )
}

function Templates({ current, busy, disabled, onPick }: { current?: string; busy: Busy; disabled: boolean; onPick(id: string): void }) {
  const { c } = useTheme()
  const [items, setItems] = useState<Template[]>(TEMPLATES_FALLBACK)
  useEffect(() => {
    let live = true
    templates().then(r => { if (live && r.items.length) setItems(r.items) }).catch(() => {})
    return () => { live = false }
  }, [])
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Modèles')}</Txt>
      <Row wrap>
        {items.map(tp => {
          const on = current === tp.id
          return (
            <Pressable key={tp.id} disabled={disabled} onPress={() => onPick(tp.id)} accessibilityRole="button" accessibilityLabel={t(tp.label)}
              accessibilityState={{ selected: on, disabled }}
              style={({ pressed }) => ({ width: 96, alignItems: 'center', gap: 4, padding: space.sm, borderRadius: radius.md,
                borderWidth: on ? 2 : StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.borderStrong, backgroundColor: c.surface,
                opacity: disabled && !on ? 0.45 : pressed ? 0.7 : 1 })}>
              <TemplateIcon id={tp.id} c={c} />
              <Txt size={11} center numberOfLines={2}>{busy === tp.id ? '…' : t(tp.label)}</Txt>
            </Pressable>
          )
        })}
      </Row>
    </View>
  )
}

/** Pictogramme 9:16 d'un modèle : où vont la tête et le jeu. */
function TemplateIcon({ id, c }: { id: string; c: Colors }) {
  const r = (x: number, y: number, w: number, h: number, fill: string) => <Rect key={`${x}${y}${fill}`} x={x} y={y} width={w} height={h} rx={1.5} fill={fill} />
  const game = c.muted, face = c.primary, face2 = c.accent, blur = c.surface3
  const parts: Record<string, ReactNode[]> = {
    plein: [r(1, 1, 16, 30, game)],
    facecam_haut: [r(1, 1, 16, 12, face), r(1, 13, 16, 18, game)],
    facecam_bas: [r(1, 1, 16, 18, game), r(1, 19, 16, 12, face)],
    incrustation: [r(1, 1, 16, 30, game), <Circle key="c" cx={6} cy={6} r={4} fill={face} />],
    duo: [r(1, 1, 16, 15, face), r(1, 16, 16, 15, face2)],
    flou_centre: [r(1, 1, 16, 30, blur), r(1, 11, 16, 10, game)],
  }
  return <Svg width={27} height={48} viewBox="0 0 18 32">{parts[id] || parts.plein}</Svg>
}

function Background({ comp, disabled, onChange }: { comp: Composition; disabled: boolean; onChange(b: Composition['background']): void }) {
  const bg = comp.background
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Fond')}</Txt>
      <View style={{ opacity: disabled ? 0.45 : 1 }} pointerEvents={disabled ? 'none' : 'auto'}>
        <Seg label={t('Fond')} value={bg.type} options={BGS.map(([k, l]) => [k, t(l)])} onChange={type => onChange({ ...bg, type })} />
      </View>
      {bg.type === 'color' ? <Swatches label={t('Couleur du fond')} value={bg.color || '#000000'} disabled={disabled}
        onChange={color => onChange({ ...bg, color })} /> : null}
    </View>
  )
}

function LayerList({ p, layers, disabled, full, onTool, onMove, onRemove }: {
  p: MontageProps; layers: Layer[]; disabled: boolean; full: boolean
  onTool(tool: MontageTool): void; onMove(id: string, d: -1 | 1): void; onRemove(id: string): void
}) {
  const { c } = useTheme()
  const dur = p.clip.end - p.clip.start
  const label = (l: Layer) => {
    const [a, b] = windowOf(l, dur)
    const vars = { name: l.name, from: fmtTime(a, true), to: fmtTime(b, true) }
    const win = l.start != null || l.end != null
    if (l.track) return win ? t('{name} · suivi · {from}–{to}', vars) : t('{name} · suivi', vars)
    return win ? t('{name} · {from}–{to}', vars) : l.name
  }
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Calques')}</Txt>
      <Txt size={12} muted>{t('Le premier de la liste passe devant ; les sous-titres restent au-dessus.')}</Txt>
      <Row wrap>
        <Button small kind={p.tool === 'rect' ? 'primary' : 'secondary'} icon="plus" disabled={disabled || full}
          title={p.tool === 'rect' ? t('Tracez…') : t('Rectangle')} onPress={() => onTool('rect')} />
        <Button small kind={p.tool === 'lasso' ? 'primary' : 'secondary'} icon="edit" disabled={disabled || full}
          title={p.tool === 'lasso' ? t('Détourez…') : t('Main levée')} onPress={() => onTool('lasso')} />
      </Row>
      {[...layers].reverse().map(l => {
        const on = l.id === p.layer
        return (
          <Pressable key={l.id} onPress={() => p.setLayer(l.id)} accessibilityRole="button" accessibilityState={{ selected: on }}
            style={{ flexDirection: 'row', alignItems: 'center', gap: 4, paddingLeft: space.md, borderRadius: radius.md,
              borderWidth: on ? 2 : StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border, backgroundColor: c.surface }}>
            <Txt small bold={on} numberOfLines={1} style={{ flex: 1 }}>{label(l)}</Txt>
            <Button small kind="ghost" title="↑" accessibilityLabel={t('Monter le calque')} disabled={disabled} onPress={() => onMove(l.id, 1)} />
            <Button small kind="ghost" title="↓" accessibilityLabel={t('Descendre le calque')} disabled={disabled} onPress={() => onMove(l.id, -1)} />
            <Button small kind="danger" icon="trash" accessibilityLabel={t('Supprimer')} disabled={disabled} onPress={() => onRemove(l.id)} />
          </Pressable>
        )
      })}
      {!layers.length ? <Txt small muted>{t('Aucun calque : choisissez un modèle ou ajoutez une zone.')}</Txt> : null}
    </View>
  )
}
