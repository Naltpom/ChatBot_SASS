// Fiche vidéo → « Analytics YouTube » (vidéo de nos chaînes) : durée moyenne regardée, part regardée, minutes
// vues, abonnés gagnés, courbe de rétention (plus forte chute, comparaison aux vidéos de même durée), sources de
// trafic. Sans la permission yt-analytics.readonly : explication et lien vers les comptes pour reconnecter.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getVideoAnalytics } from '../api'
import { num } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useChangedOrMount } from '../../../lib/hooks'
import { TRAFFIC_LABEL, biggestDrop, fmtSeconds, relativeLevel, retentionPath, type VideoAnalytics } from './youtube-analytics'
import { Icon, Skeleton } from '../../../ui/ui'

const W = 600, H = 120

export function YouTubeAnalytics({ videoId, duration }: { videoId: number; duration: number | null }) {
  const [a, setA] = useState<VideoAnalytics | null>(null)
  const [err, setErr] = useState('')
  const [loading, setLoading] = useState(false)
  const request = (refresh: boolean) => {
    getVideoAnalytics(videoId, refresh).then(setA).catch(e => setErr((e as Error).message)).finally(() => setLoading(false))
  }
  const load = (refresh = false) => {
    setLoading(true); setErr('')
    request(refresh)
  }
  const videoChanged = useChangedOrMount(videoId)
  if (videoChanged) { setA(null); setLoading(true); setErr('') }
  useEffect(() => { request(false) }, [videoId]) // eslint-disable-line react-hooks/exhaustive-deps -- request, recréée à chaque rendu, lit videoId, déjà dans le tableau

  return (
    <section className="col" style={{ gap: 10 }} aria-labelledby="t-yta">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h2 id="t-yta" style={{ margin: 0 }}>{t('Analytics YouTube')}</h2>
        {a?.available && (
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => load(true)} disabled={loading}>
            <Icon name="refresh" size={15} />{t('Actualiser')}
          </button>
        )}
      </div>
      {!a && !err && <Skeleton h={160} />}
      {err && <p className="small muted" style={{ margin: 0 }}>{err}</p>}
      {a && !a.available && <Unavailable a={a} />}
      {a?.available && <Report a={a} duration={a.duration_sec ?? duration} />}
    </section>
  )
}

function Unavailable({ a }: { a: VideoAnalytics }) {
  if (a.reason === 'not_youtube') return null
  const text = a.reason === 'disabled'
    ? t('Les analytics YouTube (rétention, durée moyenne regardée, sources de trafic) ne sont pas encore activés pour Chapote.')
    : a.reason === 'scope' ? t('Reconnectez la chaîne YouTube pour donner l’accès à ses analytics (rétention, durée moyenne regardée).')
    : a.reason === 'reconnect' ? t('La connexion de la chaîne YouTube a expiré : reconnectez-la.')
    : a.message || t('Analytics YouTube indisponibles pour le moment.')
  return (
    <div className="card col" style={{ gap: 8 }}>
      <p className="small" style={{ margin: 0 }}>{text}</p>
      {(a.reason === 'scope' || a.reason === 'reconnect') && <Link to="/comptes" className="btn btn-sm" style={{ alignSelf: 'flex-start' }}>{t('Mes réseaux')}</Link>}
    </div>
  )
}

function Report({ a, duration }: { a: VideoAnalytics; duration: number | null | undefined }) {
  const tot = a.totals || {}
  const ret = a.retention || []
  const { d, top } = retentionPath(ret, W, H)
  const drop = biggestDrop(ret)
  const level = relativeLevel(ret)
  const at = (r: number) => (duration ? fmtSeconds(r * duration) : `${Math.round(r * 100)} %`)
  const subs = tot.subscribersGained != null ? (tot.subscribersGained || 0) - (tot.subscribersLost || 0) : null
  const traffic = (a.traffic || []).filter(x => x.views)
  const maxViews = Math.max(1, ...traffic.map(x => x.views || 0))
  const kpis: [string, string][] = [
    [t('Durée moyenne regardée'), fmtSeconds(tot.averageViewDuration)],
    [t('Part regardée'), tot.averageViewPercentage != null ? `${Math.round(tot.averageViewPercentage)} %` : '—'],
    [t('Minutes regardées'), num(tot.estimatedMinutesWatched)],
    [t('Abonnés gagnés'), subs == null ? '—' : `${subs > 0 ? '+' : ''}${num(subs)}`],
  ]
  return (
    <>
      <div className="kpis2">
        {kpis.map(([l, v]) => <div key={l} className="card kpi"><div className="kpi-label">{l}</div><div className="kpi-value">{v}</div></div>)}
      </div>
      {ret.length > 0 && (
        <figure className="card col yta-ret" style={{ gap: 8, margin: 0 }}>
          <figcaption className="row" style={{ justifyContent: 'space-between' }}>
            <span className="strong small">{t('Rétention')}</span>
            {level && <span className={`small yta-level yta-${level}`}>{level === 'above' ? t('Au-dessus des vidéos de même durée') : level === 'below' ? t('En dessous des vidéos de même durée') : t('Dans la moyenne des vidéos de même durée')}</span>}
          </figcaption>
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={t('Part des spectateurs encore là au fil de la vidéo')}>
            <line x1={0} x2={W} y1={H - (1 / top) * (H - 2)} y2={H - (1 / top) * (H - 2)} className="yta-100" />
            <path d={d} className="yta-area" />
            {drop && <line x1={drop.at * W} x2={drop.at * W} y1={0} y2={H} className="yta-drop" />}
          </svg>
          <div className="row-nw tiny muted" style={{ justifyContent: 'space-between' }}>
            <span>0:00</span><span>{t('100 % = tous les spectateurs du début')}</span><span>{duration ? fmtSeconds(duration) : '100 %'}</span>
          </div>
          {drop && <p className="small" style={{ margin: 0 }}>{t('Plus forte chute vers {time} : {n} % des spectateurs partent.', { time: at(drop.at), n: drop.drop })}</p>}
        </figure>
      )}
      {traffic.length > 0 && (
        <div className="card col" style={{ gap: 8 }}>
          <span className="strong small">{t('D’où viennent les vues')}</span>
          {traffic.map(x => (
            <div key={x.source} className="yta-src">
              <span className="small ellipsis">{t(TRAFFIC_LABEL[x.source] || x.source)}</span>
              <span className="yta-bar" aria-hidden="true"><i style={{ width: `${((x.views || 0) / maxViews) * 100}%` }} /></span>
              <span className="small r">{num(x.views)}</span>
            </div>
          ))}
        </div>
      )}
      {a.period && <p className="tiny muted" style={{ margin: 0 }}>{t('Données YouTube Analytics du {start} au {end} (environ 2 jours de retard).', { start: a.period.start, end: a.period.end })}</p>}
    </>
  )
}
