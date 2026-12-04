// Onglet Moment du studio : bornes et durée du clip, frise de toute la vidéo, détail autour du clip, raison du choix.
import { View } from 'react-native'
import { durationHint } from '../../../core/clip-editor.ts'
import { fmtTime } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { Row, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { Pill } from '../../admin/ui'
import type { StudioTabProps } from '../contracts'
import { Detail } from './Detail'
import { Timeline } from './Timeline'

export function MomentTab(p: StudioTabProps) {
  const { clip } = p
  const editable = !p.readOnly && !p.locked
  const len = clip.end - clip.start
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
    </View>
  )
}
