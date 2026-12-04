// Stats → Podcasts (user story 57) : écoutes comptées par cm (Spotify, Apple et les autres n'ont pas d'API de
// statistiques pour un flux hébergé ailleurs). Une écoute = un téléchargement d'épisode, une fois par personne et par
// épisode sur 24 h, robots exclus, sans IP gardée en clair (api/src/services/cm_podcast_stats.py).
// Par émission : écoutes par jour (barres), par épisode (total, 7 jours, période), par appli.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { getAllStats } from '../../api/podcasts'
import { StatsTabs } from '../../components/StatsTabs'
import { Empty, Icon, Msg, Seg, Skeleton } from '../../components/ui'
import { CLIENT_LABEL, type PodcastStats as Stats } from '../../core/podcast.ts'
import { fmtDate } from '../../format'
import { t } from '../../i18n'
import { useLoad, useSession } from '../../session'
import './podcasts.css'

function Bars({ days }: { days: Stats['by_day'] }) {
  const max = Math.max(1, ...days.map(d => d.downloads))
  return (
    <div className="pod-bars" role="img" aria-label={t('Écoutes par jour')}>
      {days.map(d => (
        <span key={d.day} title={`${fmtDate(d.day + 'T12:00:00Z')} : ${d.downloads}`}
              style={{ height: `${Math.max(2, (d.downloads / max) * 100)}%` }} className={d.downloads ? '' : 'pod-bar-zero'} />
      ))}
    </div>
  )
}

export default function PodcastStats() {
  const { org } = useSession()
  const [days, setDays] = useState(30)
  const st = useLoad(() => getAllStats(org, days), [org, days])
  const shows = st.data?.shows || []
  return (
    <>
      <div className="page-head">
        <div><h1>{t('Statistiques')}</h1><p>{t('Écoutes des podcasts, comptées par cm : une par personne et par épisode sur 24 h, robots exclus.')}</p></div>
        <Seg label={t('Période')} value={days} onChange={setDays} options={[[7, t('{n} j', { n: 7 })], [30, t('{n} j', { n: 30 })], [90, t('{n} j', { n: 90 })], [365, t('1 an')]]} />
      </div>
      <StatsTabs />
      {st.error && <Msg kind="err">{st.error}</Msg>}
      {!st.data && st.loading && <Skeleton h={160} n={2} />}
      {st.data && shows.length === 0 && (
        <Empty title={t('Aucun podcast')} icon="mic">
          <p style={{ margin: '0 0 14px' }}>{t('Les écoutes de vos émissions s’afficheront ici.')}</p>
          <Link className="btn btn-primary" to="/podcasts"><Icon name="mic" size={16} />{t('Podcasts')}</Link>
        </Empty>
      )}
      {shows.map(s => (
        <section key={s.show.id} className="card col" style={{ gap: 14 }} aria-labelledby={`pst-${s.show.id}`}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2 id={`pst-${s.show.id}`} style={{ margin: 0, fontSize: 17 }}><Link to={`/podcasts/${s.show.id}`}>{s.show.title}</Link></h2>
            <div className="row small" style={{ gap: 16 }}>
              <span><strong>{s.period}</strong> {t('écoute(s) sur la période')}</span>
              <span className="muted">{t('{n} au total', { n: s.total })}</span>
            </div>
          </div>
          <Bars days={s.by_day} />
          {Object.keys(s.clients).length > 0 && (
            <div className="row tiny" style={{ gap: 6 }}>
              {Object.entries(s.clients).sort((a, b) => b[1] - a[1]).map(([k, n]) => (
                <span key={k} className="ptag">{t(CLIENT_LABEL[k] || CLIENT_LABEL.other)} · {n}</span>
              ))}
            </div>
          )}
          {s.episodes.length > 0 && (
            <div className="pod-table-wrap">
              <table className="pod-table">
                <thead><tr><th scope="col">{t('Épisode')}</th><th scope="col">{t('Sortie')}</th><th scope="col">{t('7 jours')}</th><th scope="col">{t('Période')}</th><th scope="col">{t('Total')}</th></tr></thead>
                <tbody>
                  {s.episodes.map(e => (
                    <tr key={e.id}>
                      <td><Link to={`/podcasts/${s.show.id}?episode=${e.id}`}>{e.title}</Link></td>
                      <td className="muted">{e.publish_at ? fmtDate(e.publish_at) : '—'}</td>
                      <td>{e.last_7d}</td><td>{e.period}</td><td><strong>{e.total}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ))}
    </>
  )
}
