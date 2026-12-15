// Réglages du calque choisi : nom, forme, zoom, bordure, suivi de l'élément, fenêtre d'affichage, effets.
import { useLayoutEffect, useRef, useState } from 'react'
import { Pressable, StyleSheet, TextInput, View } from 'react-native'
import { EFFECTS, SHAPES, clamp, srcAt, trackPatch, windowOf } from '../../../../core/apps/clip/editor/clip-compose.ts'
import type { Effect, Layer, Shape } from '../../../../core/apps/clip/jobs/clip.ts'
import { locale, t } from '../../../../lib/i18n'
import { useChanged } from '../../../../lib/hooks'
import { Button, Card, Field, Row, Seg, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { SwitchRow } from '../../../../ui/pill'
import { clipError, trackZone } from '../../api'
import type { MontageProps } from '../contracts'
import { Slider } from '../parts/Slider'
import { parseSeconds, relNow, resultTarget } from './gesture-logic'

export const PALETTE = ['#ffffff', '#000000', '#ffcc00', '#ff5a36', '#e11d48', '#7c5cd6', '#0284c7', '#30d158']
const ZOOM = { min: 0.5, max: 4, step: 0.05 }
const NAME_MAX = 40

export interface LayerPropsProps {
  p: MontageProps; layer: Layer; disabled: boolean
  onPatch(patch: Partial<Layer>): void; onError(msg: string): void
}

export function LayerProps({ p, layer, disabled, onPatch, onError }: LayerPropsProps) {
  const dur = p.clip.end - p.clip.start
  const shapes: [Shape, string][] = layer.path?.length ? [...SHAPES, ['free', 'Détouré']] : SHAPES
  const zoom = layer.zoom || 1
  return (
    <Card style={{ gap: space.md }}>
      <Field label={t('Nom')} maxLength={NAME_MAX} value={layer.name} editable={!disabled} onChangeText={name => onPatch({ name })} />
      <Choice label={t('Forme')} value={layer.shape} options={shapes} disabled={disabled} onChange={shape => onPatch({ shape })} />
      <View style={{ gap: 2 }}>
        <Row style={{ justifyContent: 'space-between' }}>
          <Txt small bold>{t('Zoom')}</Txt>
          <Txt small muted>{zoom > 1 ? t('{z}× (resserré sur l’élément)', { z: fmtZoom(zoom) })
            : zoom < 1 ? t('{z}× (plus large)', { z: fmtZoom(zoom) }) : t('{z}×', { z: fmtZoom(zoom) })}</Txt>
        </Row>
        <Slider label={t('Zoom')} min={ZOOM.min} max={ZOOM.max} step={ZOOM.step} value={clamp(zoom, ZOOM.min, ZOOM.max)}
          disabled={disabled} onChange={v => onPatch({ zoom: v })} />
      </View>
      <SwitchRow label={t('Bordure')} value={layer.border} disabled={disabled} onChange={border => onPatch({ border })} />
      {layer.border ? <Swatches label={t('Couleur de la bordure')} value={layer.border_color} disabled={disabled}
        onChange={border_color => onPatch({ border_color })} /> : null}
      <Tracking p={p} layer={layer} disabled={disabled} onPatch={onPatch} onError={onError} />
      <Display layer={layer} dur={dur} here={relNow(p.t, p.clip)} disabled={disabled} onPatch={onPatch} />
      <Choice<Effect> label={t('Entrée')} value={layer.enter} options={EFFECTS} disabled={disabled} onChange={enter => onPatch({ enter })} />
      <Choice<Effect> label={t('Sortie')} value={layer.exit} options={EFFECTS} disabled={disabled} onChange={exit => onPatch({ exit })} />
    </Card>
  )
}

const fmtZoom = (z: number) => z.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })

function Choice<T extends string>({ label, value, options, disabled, onChange }:
  { label: string; value: T; options: [T, string][]; disabled: boolean; onChange(v: T): void }) {
  return (
    <View style={{ gap: 6, opacity: disabled ? 0.45 : 1 }} pointerEvents={disabled ? 'none' : 'auto'}>
      <Txt small bold>{label}</Txt>
      <Seg<T> label={label} value={value} options={options.map(([k, l]) => [k, t(l)])} onChange={onChange} />
    </View>
  )
}

/** Couleurs proposées (fond, bordure) : pastilles, la choisie entourée. */
export function Swatches({ label, value, disabled, onChange }: { label: string; value: string; disabled?: boolean; onChange(v: string): void }) {
  const { c } = useTheme()
  const cur = value.toLowerCase()
  return (
    <View style={{ gap: 6 }} accessibilityRole="radiogroup" accessibilityLabel={label}>
      <Txt small muted>{label}</Txt>
      <Row wrap gap={space.sm}>
        {PALETTE.map(col => (
          <Pressable key={col} disabled={disabled} onPress={() => onChange(col)} accessibilityRole="radio" accessibilityLabel={col}
            accessibilityState={{ selected: cur === col, disabled: !!disabled }} hitSlop={4}
            style={{ width: 32, height: 32, borderRadius: 16, backgroundColor: col, borderWidth: cur === col ? 3 : StyleSheet.hairlineWidth * 2,
              borderColor: cur === col ? c.primary : c.borderStrong, opacity: disabled ? 0.45 : 1 }} />
        ))}
      </Row>
    </View>
  )
}

function Tracking({ p, layer, disabled, onPatch, onError }: LayerPropsProps) {
  const [busy, setBusy] = useState(false)
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const track = async () => {
    const { clip } = p
    const at = clamp(p.t, clip.start, clip.end)
    const box = srcAt(layer, at)
    setBusy(true)
    try {
      await p.flush()
      const r = await trackZone(p.job.id, { t: at, box, start: clip.start, end: clip.end })
      const now = latest.current
      if (!resultTarget(now.clip, clip.id, layer.id)) return
      if (!r.points.length) { onError(t('Élément introuvable sur ce moment : choisissez une zone plus nette.')); return }
      const [patch, msg] = trackPatch(layer, r, at, box, clip)
      now.setNote(t(msg))
      onPatch(patch)
    } catch (e) { onError(clipError(e)) } finally { setBusy(false) }
  }
  const pts = layer.track?.points ?? []
  const quality = layer.track?.quality
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Suivi')}</Txt>
      <Row wrap>
        <Button small icon="eye" disabled={disabled} loading={busy} onPress={track}
          title={busy ? t('Suivi en cours…') : layer.track ? t('Refaire le suivi ici') : t('Suivre cet élément')} />
        {layer.track ? <Button small kind="ghost" title={t('Zone fixe')} disabled={disabled} onPress={() => onPatch({ track: null, follow_size: false })} /> : null}
      </Row>
      {layer.track && (pts[0]?.length ?? 0) >= 5 ? (
        <SwitchRow label={t('Suivre sa taille')} hint={t('L’élément garde la même taille à l’écran quand il s’approche ou s’éloigne.')}
          value={!!layer.follow_size} disabled={disabled} onChange={follow_size => onPatch({ follow_size })} />
      ) : null}
      <Txt small muted>{!layer.track
        ? t('Placez la zone sur l’élément à l’image en cours (« Voir la source »), puis « Suivre » : elle le suit sur tout le moment.')
        : quality != null
          ? t('{n} positions, fiabilité {q} % : la zone prise suit l’élément (moto, ballon, personne…).', { n: pts.length, q: Math.round(quality * 100) })
          : t('{n} positions : la zone prise suit l’élément (moto, ballon, personne…).', { n: pts.length })}</Txt>
    </View>
  )
}

function Display({ layer, dur, here, disabled, onPatch }:
  { layer: Layer; dur: number; here: number; disabled: boolean; onPatch(p: Partial<Layer>): void }) {
  const [a, b] = windowOf(layer, dur)
  const whole = layer.start == null && layer.end == null
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Moment d’affichage')}</Txt>
      <SwitchRow label={t('Pendant tout le moment')} value={whole} disabled={disabled}
        onChange={v => onPatch(v ? { start: null, end: null } : { start: 0, end: Math.round(dur * 10) / 10 })} />
      {!whole ? (
        <Row wrap>
          <Txt small muted>{t('De')}</Txt>
          <Seconds label={t('Début de l’affichage')} value={a} dur={dur} disabled={disabled} onChange={start => onPatch({ start })} />
          <Button small kind="ghost" title={t('ici')} disabled={disabled} onPress={() => onPatch({ start: here })} />
          <Txt small muted>{t('à')}</Txt>
          <Seconds label={t('Fin de l’affichage')} value={b} dur={dur} disabled={disabled} onChange={end => onPatch({ end })} />
          <Button small kind="ghost" title={t('ici')} disabled={disabled} onPress={() => onPatch({ end: here })} />
          <Txt small muted>{t('s')}</Txt>
        </Row>
      ) : null}
    </View>
  )
}

/** Secondes tapées au clavier : le texte en cours reste tel quel, la valeur part dès qu'elle est lisible. */
function Seconds({ label, value, dur, disabled, onChange }: { label: string; value: number; dur: number; disabled: boolean; onChange(v: number): void }) {
  const { c } = useTheme()
  const [text, setText] = useState(String(value))
  const [focused, setFocused] = useState(false)
  const valueChanged = useChanged(value, focused)
  if (valueChanged && !focused) setText(String(value))
  return (
    <TextInput value={text} editable={!disabled} keyboardType="decimal-pad" accessibilityLabel={label} maxFontSizeMultiplier={1.6}
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
      onChangeText={v => { setText(v); const n = parseSeconds(v, dur); if (n != null) onChange(n) }}
      style={{ minWidth: 64, minHeight: 40, borderRadius: radius.sm, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong,
        backgroundColor: c.surface, color: c.text, fontSize: 16, paddingHorizontal: 10, textAlign: 'center' }} />
  )
}
