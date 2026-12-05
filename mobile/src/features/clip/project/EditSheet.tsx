// Retouche d'un clip créé : bornes, accroche, titre, légende, style des sous-titres et cadrage, puis nouveau rendu.
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { LAYOUT_LABEL, STYLE_LABEL, fmtTime, type Clip, type Job, type Layout, type Style } from '../../../core/clip.ts'
import { CLIP_MAX_SEC, CLIP_MIN_SEC, editLimit, stepperClamp } from '../../../core/clip-jobs.ts'
import { t } from '../../../lib/i18n'
import { Button, Chip, Field, Msg, Row, Seg, Sheet, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { clipError, editClip } from '../api'
import { StylePreview } from '../parts/StylePreview'

const LAYOUTS: Layout[] = ['auto', 'left', 'center', 'right', 'blur']
const STEPS: [number, string][] = [[-2, '−2'], [-0.5, '−½'], [0.5, '+½'], [2, '+2']]
const STEP_LABEL: Record<string, string> = {
  '-2': '{label} : 2 s plus tôt', '-0.5': '{label} : 0,5 s plus tôt', '0.5': '{label} : 0,5 s plus tard', '2': '{label} : 2 s plus tard',
}

type Draft = { start: number; end: number; title: string; hook: string; caption: string; style: Style; layout: Layout }
const draftOf = (c: Clip): Draft => ({ start: c.start, end: c.end, title: c.title, hook: c.hook, caption: c.caption,
  style: c.style || 'karaoke', layout: c.layout || 'auto' })

function Stepper({ label, value, onStep }: { label: string; value: number; onStep(delta: number): void }) {
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{label}</Txt>
      <Row gap={6}>
        {STEPS.slice(0, 2).map(([d, l]) => (
          <Button key={d} small title={l} onPress={() => onStep(d)} accessibilityLabel={t(STEP_LABEL[String(d)], { label })} />
        ))}
        <Txt bold center style={{ flex: 1, fontVariant: ['tabular-nums'] }}>{fmtTime(value, true)}</Txt>
        {STEPS.slice(2).map(([d, l]) => (
          <Button key={d} small title={l} onPress={() => onStep(d)} accessibilityLabel={t(STEP_LABEL[String(d)], { label })} />
        ))}
      </Row>
    </View>
  )
}

export function EditSheet({ visible, job, clip, onClose, onJob }: {
  visible: boolean; job: Job; clip: Clip; onClose(): void; onJob(j: Job): void
}) {
  const { c } = useTheme()
  const [d, setD] = useState<Draft>(() => draftOf(clip))
  const [sending, setSending] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (visible) { setD(draftOf(clip)); setErr('') } }, [visible, clip.id]) // eslint-disable-line react-hooks/exhaustive-deps -- clip suivi par id : une relecture du même clip n'efface pas la saisie en cours
  const set = (p: Partial<Draft>) => setD(prev => ({ ...prev, ...p }))
  const limit = editLimit(job, clip)
  const len = d.end - d.start
  const bad = len < CLIP_MIN_SEC || len > CLIP_MAX_SEC

  const save = async () => {
    setSending(true); setErr('')
    try {
      onJob(await editClip(job.id, clip.id, d))
      onClose()
    } catch (e) { setErr(clipError(e)) } finally { setSending(false) }
  }

  return (
    <Sheet visible={visible} title={t('Retoucher le clip')} onClose={onClose}
      footer={(
        <View style={{ gap: space.sm }}>
          {err ? <Msg kind="err">{err}</Msg> : null}
          <Button kind="primary" title={t('Enregistrer')} onPress={save} disabled={bad} loading={sending} />
          <Txt size={12} muted>{t('Bornes, accroche, style ou cadrage changés : le clip est rendu à nouveau (quelques dizaines de secondes).')}</Txt>
        </View>
      )}>
      <Stepper label={t('Début')} value={d.start} onStep={delta => set({ start: stepperClamp('start', d.start + delta, d, limit) })} />
      <Stepper label={t('Fin')} value={d.end} onStep={delta => set({ end: stepperClamp('end', d.end + delta, d, limit) })} />
      <Txt size={12} color={bad ? c.danger : c.muted}>{t('Durée : {n} s', { n: len.toFixed(1) })}</Txt>
      <Field label={t('Accroche (3 premières secondes)')} maxLength={90} value={d.hook} onChangeText={hook => set({ hook })} />
      <Field label={t('Titre')} maxLength={120} value={d.title} onChangeText={title => set({ title })} />
      <Field label={t('Légende')} multiline maxLength={2200} value={d.caption} onChangeText={caption => set({ caption })} />
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Sous-titres')}</Txt>
        <Seg<Style> label={t('Style des sous-titres')} value={d.style}
          options={(Object.entries(STYLE_LABEL) as [Style, string][]).map(([k, l]) => [k, t(l)])} onChange={style => set({ style })} />
        <StylePreview style={d.style} />
      </View>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Cadrage')}</Txt>
        <View accessibilityRole="radiogroup" accessibilityLabel={t('Cadrage')} style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
          {LAYOUTS.map(l => <Chip key={l} label={t(LAYOUT_LABEL[l])} selected={d.layout === l} onPress={() => set({ layout: l })} />)}
        </View>
      </View>
    </Sheet>
  )
}
