// Bande des clips du studio : ‹ Clip i / n ›, avancement, « Programmer », état de l'enregistrement et une puce par clip.
import { Pressable, ScrollView, StyleSheet, View } from 'react-native'
import { fmtTime, type Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { CLIP_STATE, LOCKED } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { finalDuration } from '../../../../core/apps/clip/editor/clip-derush.ts'
import { PUBLICATION_MARK } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { t } from '../../../../lib/i18n'
import { Button, Icon, IconButton, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { useToneColor } from '../../../../ui/pill'
import { SAVE_LABEL, type SaveStatus } from './autosave-logic'

export interface ClipStripProps {
  clips: Clip[]; index: number; readOnly: boolean; t: number; save: SaveStatus | null
  onGo(i: number): void; onAdd(): void; onSchedule(): void
}

export function ClipStrip({ clips, index, readOnly, t: time, save, onGo, onAdd, onSchedule }: ClipStripProps) {
  const { c } = useTheme()
  const tone = useToneColor()
  const done = clips.filter(x => x.status === 'done').length
  const making = clips.filter(x => LOCKED.has(x.status)).length
  const drafts = clips.filter(x => x.status === 'draft').length
  const progress = [
    done > 1 ? t('{n} créés', { n: done }) : t('{n} créé', { n: done }),
    making ? t('{n} en création', { n: making }) : '',
    drafts ? t('{n} à valider', { n: drafts }) : '',
  ].filter(Boolean).join(' · ')
  return (
    <View style={{ gap: space.sm }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Row gap={2}>
          <IconButton icon="left" label={t('Clip précédent')} onPress={() => onGo(index - 1)} size={40} />
          <Txt bold accessibilityRole="header">{t('Clip {i} / {n}', { i: index + 1, n: clips.length })}</Txt>
          <IconButton icon="right" label={t('Clip suivant')} onPress={() => onGo(index + 1)} size={40} />
        </Row>
        {save ? <Txt small muted>{t(SAVE_LABEL[save])}</Txt> : null}
      </Row>
      <Row wrap style={{ justifyContent: 'space-between' }}>
        <Txt small muted>{progress}</Txt>
        {done > 0 ? (
          <Button small icon="calendar" onPress={onSchedule}
            title={done > 1 ? t('Programmer les {n} clips', { n: done }) : t('Programmer le clip')} />
        ) : null}
      </Row>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}
        accessibilityLabel={t('Clips du projet')}>
        {clips.map((x, i) => {
          const st = CLIP_STATE[x.status] ?? { label: x.status, tone: 'muted' as const }
          const on = i === index
          const meta = [`${Math.round(finalDuration(x))} s`, x.score != null ? String(x.score) : '', x.publication ? PUBLICATION_MARK[x.publication.state] : ''].filter(Boolean).join(' · ')
          return (
            <Pressable key={x.id} onPress={() => onGo(i)} accessibilityRole="button" accessibilityState={{ selected: on }}
              accessibilityLabel={t('Clip {i} : {title}, {state}', { i: i + 1, title: x.title || t('Moment'), state: t(st.label) })}
              style={({ pressed }) => [styles.chip, { borderColor: on ? c.ink : c.borderStrong, backgroundColor: on ? c.surface : c.surface2,
                opacity: pressed ? 0.7 : 1 }]}>
              <Row gap={6}>
                <View style={[styles.dot, { backgroundColor: tone(st.tone) }]} />
                <Txt size={12} bold>#{i + 1}</Txt>
                <Txt size={12} numberOfLines={1} style={{ flexShrink: 1 }}>{x.title || t('Moment')}</Txt>
              </Row>
              <Txt size={11} muted numberOfLines={1}>{meta}</Txt>
            </Pressable>
          )
        })}
        {!readOnly ? (
          <Pressable onPress={onAdd} accessibilityRole="button"
            style={({ pressed }) => [styles.chip, { borderStyle: 'dashed', borderColor: c.borderStrong, justifyContent: 'center', opacity: pressed ? 0.7 : 1 }]}>
            <Row gap={4}>
              <Icon name="plus" size={15} color={c.text} />
              <Txt size={12} bold>{t('Moment à {t}', { t: fmtTime(time) })}</Txt>
            </Row>
          </Pressable>
        ) : null}
      </ScrollView>
    </View>
  )
}

const styles = StyleSheet.create({
  chip: { width: 150, minHeight: 52, paddingHorizontal: 10, paddingVertical: 6, borderRadius: radius.sm, borderWidth: 1.5, gap: 2 },
  dot: { width: 8, height: 8, borderRadius: 4 },
})
