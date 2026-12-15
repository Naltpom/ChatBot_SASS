// Avancement d'un projet étape par étape ; en échec, relance à l'étape qui a échoué.
import { View } from 'react-native'
import { STEPS, type Job, type Step } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Icon, Msg, Row, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { Bar } from '../../../../ui/pill'

function Dot({ status }: { status: Step['status'] }) {
  const { c } = useTheme()
  const color = { done: c.ok, running: c.primary, error: c.danger, todo: c.borderStrong }[status]
  return (
    <View style={{ width: 22, height: 22, borderRadius: 11, alignItems: 'center', justifyContent: 'center',
      backgroundColor: status === 'todo' ? 'transparent' : `${color}26`, borderWidth: 2, borderColor: color }}>
      {status === 'done' ? <Icon name="check" size={13} color={color} strokeWidth={2.6} /> : null}
      {status === 'error' ? <Txt size={12} bold color={color}>!</Txt> : null}
    </View>
  )
}

const STATE_LABEL: Record<Step['status'], string> = { done: 'terminée', running: 'en cours', error: 'en échec', todo: 'à venir' }

export function StepsCard({ job, onRetry, retrying }: { job: Job; onRetry(): void; retrying?: boolean }) {
  const failed = job.status === 'error' || job.status === 'interrupted'
  return (
    <Card>
      <View accessibilityLiveRegion="polite" accessibilityLabel={t('Avancement')} style={{ gap: space.md }}>
        {STEPS.map(([k, label]) => {
          const st = job.steps[k] ?? { status: 'todo', progress: 0 }
          const pct = Math.round(Math.max(0, Math.min(1, st.progress || 0)) * 100)
          return (
            <Row key={k} gap={space.md} style={{ alignItems: 'flex-start' }}>
              <Dot status={st.status} />
              <View style={{ flex: 1, minWidth: 0, gap: 4 }}
                accessible accessibilityLabel={`${t(label)} : ${t(STATE_LABEL[st.status])}${st.status === 'running' ? ` ${pct} %` : ''}`}>
                <Row style={{ justifyContent: 'space-between' }}>
                  <Txt small bold muted={st.status === 'todo'}>{t(label)}</Txt>
                  {st.status === 'running' ? <Txt size={12} muted style={{ fontVariant: ['tabular-nums'] }}>{pct} %</Txt> : null}
                </Row>
                {st.status === 'running' ? <Bar value={pct} max={100} /> : null}
                {st.detail && st.status !== 'todo' ? <Txt size={12} muted numberOfLines={2}>{st.detail}</Txt> : null}
              </View>
            </Row>
          )
        })}
      </View>
      {failed && (job.error || job.message) ? <Msg kind="err">{job.error || job.message}</Msg> : null}
      {failed ? (
        <Button kind="primary" icon="refresh" title={t('Relancer là où ça s’est arrêté')} onPress={onRetry} loading={retrying} />
      ) : job.message ? <Txt small muted>{job.message}</Txt> : null}
    </Card>
  )
}
