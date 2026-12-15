// Réglages → « Outils du serveur » : outils présents (ffmpeg, yt-dlp, Whisper…) et disque.
import { TOOL_LABEL } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import type { Status } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Card, Msg, Row, Skeleton, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'

export function ServerSection({ status }: { status: Status | null }) {
  if (!status) return <Skeleton h={96} />
  return (
    <Card style={{ gap: space.md }}>
      <Row gap={6} wrap>
        {Object.entries(status.tools).map(([k, ok]) => <Pill key={k} tone={ok ? 'ok' : 'danger'} dot>{TOOL_LABEL[k] ? t(TOOL_LABEL[k]) : k}</Pill>)}
      </Row>
      {status.disk
        ? <Txt small muted>{t('Disque : {free} Go libres sur {total} Go.', { free: status.disk.free_gb, total: status.disk.total_gb })}</Txt>
        : null}
      {!status.ready ? <Msg kind="err">{t('Outils manquants : reconstruisez l’image de l’API (requirements.txt).')}</Msg> : null}
    </Card>
  )
}
