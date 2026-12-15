// Onglet Moment du studio : bornes et durée finale du clip, frise de toute la vidéo, détail autour du clip, raison du
// choix, dérush.
import { View } from 'react-native'
import { durationHint } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { finalDuration } from '../../../../core/apps/clip/editor/clip-derush.ts'
import { fmtTime } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Row, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import type { StudioTabProps } from '../contracts'
import { Detail } from './Detail'
import { DerushPanel, type DerushPanelProps } from './DerushPanel'
import { Timeline } from './Timeline'

export type MomentTabProps = StudioTabProps & Pick<DerushPanelProps, 'computed' | 'setComputed'>

export function MomentTab(p: MomentTabProps) {
  const { clip } = p
  const editable = !p.readOnly && !p.locked
  const len = finalDuration(clip)
  const hint = durationHint(len)
  const bounds = (start: number, end: number) => { if (editable) p.setBounds(start, end) }
  return (
    <View style={{ gap: space.md }}>
      <Row wrap style={{ alignItems: 'center' }}>
        <Txt small>
          {`${fmtTime(clip.start, true)} → ${fmtTime(clip.end, true)} · `}
          <Txt small bold>{`${len.toFixed(1)} s`}</Txt>
        </Txt>
        <Pill tone={hint.tone}>{t(hint.label)}</Pill>
      </Row>
      <Timeline duration={p.duration} clips={p.clips} sel={clip.id} t={p.t} heatmap={p.job.source?.heatmap || []} words={p.words}
        editable={editable} onSeek={p.seek} onSelect={p.select} onBounds={bounds} onDragging={p.setDragging} />
      <Detail clip={clip} words={p.words} t={p.t} duration={p.duration} editable={editable}
        onSeek={p.seek} onBounds={bounds} onDragging={p.setDragging} />
      {clip.reason ? <Txt small muted>{clip.reason}</Txt> : null}
      <DerushPanel jobId={p.job.id} clip={clip} editable={editable} t={p.t} update={p.update} seek={p.seek}
        computed={p.computed} setComputed={p.setComputed} />
    </View>
  )
}
