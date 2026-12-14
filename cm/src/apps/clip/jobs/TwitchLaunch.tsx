// Clip Maker → Nouveau, Twitch : feuille de lancement d'un projet par clip choisi ou d'un passage d'un stream, avec les
// mêmes réglages que les autres sources ; les clips refusés par une limite restent affichés.
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../../../api.ts'
import { Msg, Sheet, Skeleton } from '../../../ui/ui'
import { useAdmin } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { fmtTime, type LaunchSettings, type Options } from '../../../core/apps/clip/jobs/clip.ts'
import { launchMode, launchOptions, optionsOf } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { CLIP_ERROR, canLaunch, claudeReady, clipErrorCode, quotaLines, sourceTooLong } from '../../../core/apps/clip/jobs/clip-access.ts'
import { clipTwitchErrorLabel, launchTitle, refusedLine, type TwitchClipJobs, type TwitchLaunch } from '../../../core/apps/clip/jobs/clip-twitch.ts'
import * as api from '../api'
import { useAutoSchedule } from './AutoSchedule'
import { CLIP_ROOT, QuotaNote } from './home-parts'
import { LaunchFooter } from './LaunchFooter'
import { OptionsForm } from './Options'

export const twitchErrorText = (e: unknown): string => {
  const label = clipTwitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

export function TwitchLaunchSheet({ launch, onClose }: { launch: TwitchLaunch; onClose: () => void }) {
  const run = useAdmin()
  const nav = useNavigate()
  const [settings, setSettings] = useState<LaunchSettings | null>(null)
  const [opts, setOpts] = useState<Options | null>(null)
  const [err, setErr] = useState('')
  const [sending, setSending] = useState(false)
  const [refused, setRefused] = useState<TwitchClipJobs['refused']>(null)
  const loadSettings = useCallback(() => {
    run(api.getSettings).then(s => { setSettings(s); setOpts(o => o ?? optionsOf(s)) }).catch(e => setErr(twitchErrorText(e)))
  }, [run])
  useEffect(loadSettings, [loadSettings])
  const hasKey = claudeReady(settings)
  const auto = useAutoSchedule(!!opts && launchMode(opts, hasKey) === 'ai')
  const tooLong = launch.kind === 'vod' ? sourceTooLong({ duration: launch.end - launch.start }, settings) : null
  const blocked = quotaLines(settings?.quota).filter(l => l.tone !== 'muted')
  const start = async () => {
    if (!opts || auto.problems.length) return
    setErr(''); setSending(true)
    const sent = launchOptions(opts, { hasKey, auto: auto.payload() })
    try {
      if (launch.kind === 'vod') {
        const body = { ...sent, account_id: launch.account_id, start: launch.start, end: launch.end }
        const job = await run(() => api.createTwitchVodJob(launch.video.id, body))
        nav(`${CLIP_ROOT}/${job.id}`)
        return
      }
      const body = { ...sent, account_id: launch.account_id, clip_ids: launch.clips.map(c => c.id) }
      const r = await run(() => api.createTwitchClipJobs(body))
      if (r.refused) { setRefused(r.refused); setSending(false); return }
      nav(r.items.length === 1 ? `${CLIP_ROOT}/${r.items[0].id}` : `${CLIP_ROOT}?onglet=projets`)
    } catch (e) {
      setErr(twitchErrorText(e)); setSending(false)
      if (e instanceof ApiError && clipErrorCode(e.data) === CLIP_ERROR.quota) loadSettings()
    }
  }
  const refusedText = refusedLine(refused)
  const title = launchTitle(launch)
  const reasons = [
    ...(err ? [err] : []),
    ...blocked.map(l => t(l.text, l.vars)),
    ...(auto.problems.length ? [t('Programmer automatiquement : {problem}', { problem: t(auto.problems[0]) })] : []),
  ]
  return (
    <Sheet title={t('Nouveau projet')} onClose={onClose} className="pc-sheet">
      <div className="col pc-sheet-body">
        <article className="pc-src-card">
          <span className="strong">{t(title.text, title.vars)}</span>
          {launch.kind === 'clips' && (
            <ul className="small muted pc-launch-clips">
              {launch.clips.map(c => <li key={c.id}><span className="ellipsis">{c.title || t('Clip sans titre')}</span><span>{fmtTime(c.duration)}</span></li>)}
            </ul>
          )}
          {tooLong && <QuotaNote line={tooLong} />}
        </article>
        {refusedText && (
          <>
            <Msg kind="info">{t(refusedText.text, refusedText.vars)}</Msg>
            <Link className="btn btn-primary" to={`${CLIP_ROOT}?onglet=projets`}>{t('Voir les projets')}</Link>
          </>
        )}
        {!refusedText && opts && (
          <OptionsForm value={opts} onChange={setOpts} hasKey={hasKey} auto={auto} duration={launch.kind === 'vod' ? launch.end - launch.start : null} />
        )}
        {!refusedText && !opts && !err && <Skeleton h={160} />}
        {!refusedText && (
          <LaunchFooter label={t('Lancer le découpage')} sending={sending} onLaunch={start} reasons={reasons}
                        disabled={!opts || sending || !!tooLong || !canLaunch(settings?.quota) || auto.problems.length > 0} />
        )}
      </div>
    </Sheet>
  )
}
