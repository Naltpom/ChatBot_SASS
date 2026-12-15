// Coupes du dérush d'un clip : frise du moment (toucher une coupe l'active ou la désactive), propositions « hors sujet »
// de l'IA à accepter ou refuser, puis les coupes par sorte, chacune activable, avec la durée coupée.
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { fmtTime, type Clip, type Cut } from '../../../../core/apps/clip/jobs/clip.ts'
import { CUT_KIND_LABEL, cutGroups, dropCut, fmtSec, offTopicProposals, setCutActive } from '../../../../core/apps/clip/editor/clip-derush.ts'
import { t } from '../../../../lib/i18n'
import { Button, Icon, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import { cutAt, cutBoxes } from './derush-logic'

const STRIP_H = 28
/** Distance (px) à laquelle un toucher sur la frise prend encore la coupe la plus proche. */
const HIT = 10
const CHECK = 22

export interface DerushCutsProps {
  clip: Clip; on: boolean; t: number; disabled: boolean
  onSeek(t: number): void; onChange(cuts: Cut[]): void
}

export function DerushCuts({ clip, on, t: time, disabled, onSeek, onChange }: DerushCutsProps) {
  const cuts = clip.cuts || []
  if (!cuts.length) return null
  return (
    <View style={{ gap: space.sm }}>
      <CutStrip clip={clip} on={on} t={time} disabled={disabled} onToggle={i => onChange(setCutActive(cuts, i, !cuts[i].active))} />
      {!on ? <Txt size={12} muted>{t('Rythme « Aucun » : les coupes sont gardées mais pas appliquées.')}</Txt> : null}
      <Proposals cuts={cuts} disabled={disabled} onSeek={onSeek} onChange={onChange} />
      <CutList cuts={cuts} disabled={disabled} onSeek={onSeek} onChange={onChange} />
    </View>
  )
}

/** Frise du moment : coupes appliquées en plein, les autres en clair, propositions en pointillé ; tête de lecture. */
function CutStrip({ clip, on, t: time, disabled, onToggle }: { clip: Clip; on: boolean; t: number; disabled: boolean; onToggle(i: number): void }) {
  const { c } = useTheme()
  const [width, setWidth] = useState(0)
  const boxes = cutBoxes(clip.cuts, clip.start, clip.end, width)
  const head = width > 0 && time >= clip.start && time <= clip.end ? (time - clip.start) / (clip.end - clip.start) * width : null
  const press = (x: number) => { const i = cutAt(boxes, x, HIT); if (i != null) onToggle(i) }
  return (
    <Pressable disabled={disabled} onPress={e => press(e.nativeEvent.locationX)} onLayout={e => setWidth(Math.round(e.nativeEvent.layout.width))}
      accessibilityLabel={t('Coupes sur le moment')} accessibilityHint={t('Touchez une coupe pour l’appliquer ou non.')}
      style={{ height: STRIP_H, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
      {boxes.map(b => (
        <View key={b.index} pointerEvents="none" style={{
          position: 'absolute', top: 4, bottom: 4, left: b.x, width: b.w, borderRadius: 2,
          backgroundColor: b.active && on ? c.danger : b.proposal ? 'transparent' : `${c.danger}40`,
          borderWidth: b.proposal ? 1 : 0, borderStyle: 'dashed', borderColor: c.danger,
        }} />
      ))}
      {head != null ? <View pointerEvents="none" style={{ position: 'absolute', top: 0, bottom: 0, left: head - 1, width: 2, backgroundColor: c.text }} /> : null}
    </Pressable>
  )
}

function CutTime({ cut, onSeek }: { cut: Cut; onSeek(t: number): void }) {
  const at = fmtTime(cut.start, true)
  return (
    <Pressable onPress={() => onSeek(cut.start)} accessibilityRole="button" accessibilityLabel={t('Aller à {t} dans la vidéo', { t: at })}
      style={{ flex: 1, minWidth: 0, minHeight: 44, justifyContent: 'center' }}>
      <Txt small style={{ fontVariant: ['tabular-nums'] }}>{`${at} · ${fmtSec(cut.end - cut.start)}`}</Txt>
      {cut.reason ? <Txt size={12} muted numberOfLines={2}>{cut.reason}</Txt> : null}
    </Pressable>
  )
}

/** Propositions « hors sujet » de l'IA : jamais appliquées sans acceptation ; refusées, elles sont retirées. */
function Proposals({ cuts, disabled, onSeek, onChange }: { cuts: Cut[]; disabled: boolean; onSeek(t: number): void; onChange(cuts: Cut[]): void }) {
  const rows = offTopicProposals(cuts)
  if (!rows.length) return null
  return (
    <View accessibilityLabel={t('Hors sujet proposé par l’IA')} style={{ gap: space.xs }}>
      <Txt small bold>{t('Hors sujet proposé par l’IA')}</Txt>
      {rows.map(({ cut, index }) => (
        <Row key={index} wrap>
          <CutTime cut={cut} onSeek={onSeek} />
          <Button small kind="primary" title={t('Accepter')} disabled={disabled} onPress={() => onChange(setCutActive(cuts, index, true))} />
          <Button small title={t('Refuser')} disabled={disabled} onPress={() => onChange(dropCut(cuts, index))} />
        </Row>
      ))}
    </View>
  )
}

/** Coupes par sorte, repliées ; chaque coupe activable ; durée coupée par sorte. */
function CutList({ cuts, disabled, onSeek, onChange }: { cuts: Cut[]; disabled: boolean; onSeek(t: number): void; onChange(cuts: Cut[]): void }) {
  const { c } = useTheme()
  const [open, setOpen] = useState<string[]>([])
  return (
    <View style={{ gap: space.xs }}>
      {cutGroups(cuts).map(g => {
        const shown = open.includes(g.kind)
        return (
          <View key={g.kind}>
            <Pressable onPress={() => setOpen(o => shown ? o.filter(k => k !== g.kind) : [...o, g.kind])}
              accessibilityRole="button" accessibilityState={{ expanded: shown }}
              style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 44 }}>
              <Icon name={shown ? 'down' : 'right'} size={14} color={c.muted} />
              <Txt small bold style={{ flexShrink: 1 }}>{t(g.label)}</Txt>
              <Pill tone="muted">{String(g.rows.length)}</Pill>
              <Txt size={12} muted>{`−${fmtSec(g.seconds)}`}</Txt>
            </Pressable>
            {shown ? g.rows.map(({ cut, index }) => (
              <Row key={index}>
                <Pressable disabled={disabled} onPress={() => onChange(setCutActive(cuts, index, !cut.active))} hitSlop={11}
                  accessibilityRole="checkbox" accessibilityState={{ checked: cut.active, disabled }}
                  accessibilityLabel={t('Appliquer la coupe : {what}', { what: cut.reason || t(CUT_KIND_LABEL[cut.kind]) })}
                  style={{ width: CHECK, height: CHECK, borderRadius: 5, alignItems: 'center', justifyContent: 'center', opacity: disabled ? 0.5 : 1,
                    borderWidth: StyleSheet.hairlineWidth * 3, borderColor: cut.active ? c.primary : c.borderStrong,
                    backgroundColor: cut.active ? c.primary : c.surface }}>
                  {cut.active ? <Icon name="check" size={14} color={c.onPrimary} /> : null}
                </Pressable>
                <CutTime cut={cut} onSeek={onSeek} />
              </Row>
            )) : null}
          </View>
        )
      })}
    </View>
  )
}
