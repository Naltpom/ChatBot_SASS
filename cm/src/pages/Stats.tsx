// Statistiques du périmètre (espace + groupe) sur une période : totaux, détail par plateforme (avec
// les seuls chiffres que chaque plateforme fournit vraiment), par compte, meilleurs moments pour
// publier (jour × heure, en heure locale) et vidéos qui marchent le mieux.
import { useMemo, useState } from 'react'
import { PlatformLogo } from '../components/PlatformLogo'
import { Link } from 'react-router-dom'
import { getAccounts, getFunnel, getOverview, getStats, getVideos, syncAccount, PLATFORM_LABEL, type DetailedStats, type Metric, type Platform } from '../api'
import ViewsChart, { type ChartMode } from '../components/ViewsChart'
import { StatsTabs } from '../components/StatsTabs'
import { ExportSheet, FunnelCard, useImportableTikTok } from '../components/TikTokExport'
import { NoAccount } from '../components/NoAccount'
import { Avatar, Delta, Empty, Icon, Msg, Seg, Skeleton } from '../components/ui'
import { METRIC_LABEL, num, pct, short } from '../format'
import { useLoad, useSession } from '../session'
import { LiveCount, SearchBox, SortControl, useListState } from '../components/list'
import { locale, t } from '../i18n'
import { can, cmPlatform } from '../platforms'

const ALL: Metric[] = ['followers', 'views', 'likes', 'comments', 'shares', 'saves']
const SLOTS = ['0h', '3h', '6h', '9h', '12h', '15h', '18h', '21h']
const DOW = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim']
const DAY_NAMES = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']

function Heatmap({ posts }: { posts: DetailedStats['posts'] }) {
  const grid = useMemo(() => {
    const g = Array.from({ length: 7 }, () => Array.from({ length: 8 }, () => ({ n: 0, views: 0 })))
    for (const p of posts) {
      if (p.views == null) continue
      const d = new Date(p.published_at)
      const c = g[(d.getDay() + 6) % 7][Math.floor(d.getHours() / 3)]
      c.n++; c.views += p.views
    }
    return g
  }, [posts])
  const avgs = grid.flat().filter(c => c.n).map(c => c.views / c.n)
  const max = Math.max(1, ...avgs)
  let best: { d: number; s: number; avg: number } | null = null
  grid.forEach((row, d) => row.forEach((c, s) => { if (c.n && (!best || c.views / c.n > best.avg)) best = { d, s, avg: c.views / c.n } }))
  const b = best as { d: number; s: number; avg: number } | null
  if (!avgs.length) return <p className="muted small">{t('La carte se remplit dès que des vidéos avec des vues sont relevées sur la période.')}</p>
  return (
    <div className="col" style={{ gap: 12 }}>
      {b && <p className="small">{t('Meilleur créneau :')} <strong>{t('{day} entre {from} h et {to} h', { day: t(DAY_NAMES[b.d]), from: b.s * 3, to: b.s * 3 + 3 })}</strong> · {t('{n} vues en moyenne.', { n: short(Math.round(b.avg)) })}</p>}
      <div className="heat" role="table" aria-label={t('Vues moyennes par jour et par tranche de 3 heures')}>
        <span />
        {SLOTS.map(s => <span key={s} className="hl" role="columnheader">{s}</span>)}
        {grid.map((row, d) => (
          <div key={d} style={{ display: 'contents' }} role="row">
            <span className="lab" role="rowheader">{t(DOW[d])}</span>
            {row.map((c, s) => (
              <span key={s} role="cell" className="cell" title={c.n ? t('{day} {slot} : {n} vidéo(s), {avg} vues en moyenne', { day: t(DOW[d]), slot: SLOTS[s], n: c.n, avg: short(Math.round(c.views / c.n)) }) : t('{day} {slot} : aucune vidéo', { day: t(DOW[d]), slot: SLOTS[s] })}
                    style={c.n ? { background: `color-mix(in srgb, var(--brand) ${Math.round(18 + 82 * (c.views / c.n) / max)}%, var(--surface-2))` } : undefined}>
                <span className="sr-only">{c.n ? t('{n} vidéo(s), {avg} vues en moyenne', { n: c.n, avg: Math.round(c.views / c.n) }) : t('aucune vidéo')}</span>
              </span>
            ))}
          </div>
        ))}
      </div>
      <p className="tiny muted">{t('Heure de publication dans votre fuseau. Plus la case est foncée, plus les vidéos publiées à ce moment ont été vues.')}</p>
    </div>
  )
}

function MetricCell({ m, row, available }: { m: Metric; row: Record<string, any>; available: boolean }) {
  const v = row[m] as number | null
  return (
    <div>
      <div className="m-label">{t(METRIC_LABEL[m])}</div>
      {available ? (
        <div className="m-value">{short(v)}{m === 'followers' && row.followers_delta != null && <span className="tiny" style={{ marginLeft: 6 }}><Delta value={row.followers_delta} /></span>}</div>
      ) : <div className="na">{t('non fourni')}</div>}
    </div>
  )
}

/** Vues faites sur la période (toutes vidéos), part du total, et abonnés gagnés pour 1 000 vues : ce qui convertit. */
function PlatformGains({ gained, share, platform }: { gained: { views: number | null; followers: number | null } | undefined; share: number | null; platform: Platform }) {
  if (!gained || gained.views == null) return null
  const per1000 = gained.followers != null && gained.views > 0 ? (gained.followers / gained.views) * 1000 : null
  return (
    <div className="col" style={{ gap: 4 }}>
      {share != null && <div className="bar" aria-hidden="true"><span style={{ width: `${Math.round(100 * share)}%`, background: cmPlatform(platform)?.color }} /></div>}
      <span className="tiny muted">
        {t('{n} vues faites sur la période', { n: short(gained.views) })}
        {share != null ? ` (${t('{n} %', { n: Math.round(100 * share) })})` : ''}
        {per1000 != null ? ` · ${t('{n} abonnés pour 1 000 vues', { n: per1000.toLocaleString(locale(), { maximumFractionDigits: 1 }) })}` : ''}
      </span>
    </div>
  )
}

type AccSort = 'views' | 'posts' | 'engagement_rate' | 'followers' | 'followers_delta' | 'likes' | 'name'
const ACC_SORTS: [AccSort, string][] = [['views', 'Vues'], ['followers', 'Abonnés'], ['followers_delta', 'Abonnés gagnés'],
  ['engagement_rate', 'Engagement'], ['posts', 'Vidéos'], ['likes', 'J’aime'], ['name', 'Nom']]

export default function Stats() {
  const { group } = useSession()
  const [days, setDays] = useState(30)
  const [sort, setSort] = useState<'views' | 'engagement' | 'likes' | 'comments' | 'shares'>('views')
  const acc = useListState<AccSort>('views', s => (s === 'name' ? 'asc' : 'desc'), 'c')
  const st = useLoad(s => getStats(s, days, { q: acc.q || undefined, sort: acc.sort, order: acc.order }), [days, acc.q, acc.sort, acc.order])
  // Ancien « Accueil » : courbe jour par jour et publications en échec, dans la même page.
  const ov = useLoad(s => getOverview(s, days), [days])
  const [metric, setMetric] = useState<'views' | 'followers'>('views')
  const [chartMode, setChartMode] = useState<ChartMode>('daily')
  // Gains de la période par plateforme (somme des gains du jour, compte par compte) : vues faites et abonnés gagnés.
  const gains = useMemo(() => {
    const out: Partial<Record<Platform, { views: number | null; followers: number | null }>> = {}
    for (const pt of (ov.data?.series || []).slice(1)) {
      for (const [p, v] of Object.entries(pt.by_platform) as [Platform, NonNullable<typeof pt.by_platform[Platform]>][]) {
        const g = out[p] ??= { views: null, followers: null }
        if (v.views_gained != null) g.views = (g.views ?? 0) + v.views_gained
        if (v.followers_gained != null) g.followers = (g.followers ?? 0) + v.followers_gained
      }
    }
    return out
  }, [ov.data])
  const gainedTotal = Object.values(gains).reduce((s, g) => s + (g?.views ?? 0), 0)
  const top = useLoad(s => getVideos(s, { sort, days, limit: 12 }), [sort, days])
  const funnel = useLoad(s => getFunnel(s, days), [days])
  const importable = useImportableTikTok()
  const [importing, setImporting] = useState(false)
  const d = st.data
  const { scope, orgOf } = useSession()
  const [syncing, setSyncing] = useState<string | null>(null)
  const [syncMsg, setSyncMsg] = useState('')
  // Relit chaque compte affiché (Instagram : tous les Reels, une fois par heure et par compte).
  const syncAll = async () => {
    setSyncMsg('')
    const list = await getAccounts(scope)
    let ok = 0, later = 0
    for (let i = 0; i < list.length; i++) {
      setSyncing(`${i + 1}/${list.length}`)
      try { await syncAccount(orgOf(list[i].platform, list[i].id), list[i]); ok++ } catch { later++ }
    }
    setSyncing(null)
    setSyncMsg(`${ok > 1 ? t('{n} comptes actualisés', { n: ok }) : t('{n} compte actualisé', { n: ok })}${later ? ` · ${later > 1 ? t('{n} déjà actualisés il y a peu', { n: later }) : t('{n} déjà actualisé il y a peu', { n: later })}` : ''}.`)
    st.reload(); top.reload()
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Statistiques')}</h1>
          <p>{t('Chiffres relevés plusieurs fois par jour, sur les comptes affichés.')}</p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn btn-sm" disabled={syncing !== null} onClick={syncAll}>
            <Icon name="refresh" size={16} />{syncing ? t('Actualisation… {progress}', { progress: syncing }) : t('Actualiser les chiffres')}
          </button>
          <Seg label={t('Période')} value={days} onChange={setDays} options={[[7, t('{n} j', { n: 7 })], [30, t('{n} j', { n: 30 })], [90, t('{n} j', { n: 90 })], [365, t('1 an')]]} />
        </div>
      </div>
      <StatsTabs />
      {syncMsg && <Msg>{syncMsg}</Msg>}
      {st.error && <Msg kind="err">{st.error}</Msg>}
      {!d && st.loading && <div className="kpis k6"><Skeleton h={104} n={6} /></div>}
      {d && d.totals.accounts === 0 && (
        <NoAccount title={t('Connectez un compte pour voir ses chiffres')} icon="chart">
          {t('Abonnés, vues et publications de vos comptes TikTok, YouTube, Instagram, Threads et Facebook, relevés plusieurs fois par jour.')}
        </NoAccount>
      )}
      {d && d.totals.accounts > 0 && (
        <>
          <section className="kpis k6" aria-label={t('Totaux')}>
            <div className="kpi"><div className="kpi-label">{t('Abonnés')}</div><div className="kpi-value">{short(d.totals.followers)}</div>
              <div className="kpi-sub">{d.totals.followers_delta != null ? <><Delta value={d.totals.followers_delta} /> {t('en {n} j', { n: days })}</> : d.totals.accounts > 1 ? t('{n} comptes', { n: d.totals.accounts }) : t('{n} compte', { n: d.totals.accounts })}</div></div>
            <div className="kpi"><div className="kpi-label">{t('Vues')}</div><div className="kpi-value">{short(ov.data?.totals.views_gained)}</div>
              <div className="kpi-sub">{t('faites en {n} j, toutes vidéos', { n: days })}</div></div>
            <div className="kpi"><div className="kpi-label">{t('Engagement')}</div><div className="kpi-value">{pct(d.totals.engagement_rate)}</div>
              <div className="kpi-sub">{t('{n} interactions sur les vidéos publiées', { n: short(d.totals.interactions) })}</div></div>
            <div className="kpi"><div className="kpi-label">{t('Vidéos')}</div><div className="kpi-value">{num(d.totals.posts)}</div>
              <div className="kpi-sub">{t('publiées en {n} j', { n: days })}</div></div>
            <div className="kpi"><div className="kpi-label">{t('J’aime')}</div><div className="kpi-value">{short(d.totals.likes)}</div>
              <div className="kpi-sub">{t('{n} commentaires', { n: short(d.totals.comments) })}</div></div>
            <div className="kpi"><div className="kpi-label">{t('Partages')}</div><div className="kpi-value">{short(d.totals.shares)}</div>
              <div className="kpi-sub">{d.totals.saves != null ? t('{n} enregistrements', { n: short(d.totals.saves) }) : t('TikTok et Instagram')}</div></div>
          </section>

          {(ov.data?.totals.failed_recent || 0) > 0 && (
            <Msg kind="err">{ov.data!.totals.failed_recent > 1 ? t('{n} publications en échec ces 7 derniers jours.', { n: ov.data!.totals.failed_recent }) : t('{n} publication en échec ces 7 derniers jours.', { n: ov.data!.totals.failed_recent })} <Link to="/planning">{t('Voir le planning')}</Link></Msg>
          )}
          {funnel.data && <FunnelCard data={funnel.data} onImport={importable.length ? () => setImporting(true) : null} />}

          {ov.data && (
            <section className="card col" aria-labelledby="t-courbe">
              <div className="card-head">
                <h2 id="t-courbe">{metric === 'views'
                  ? (chartMode === 'daily' ? t('Vues gagnées par jour') : t('Vues cumulées'))
                  : (chartMode === 'daily' ? t('Abonnés gagnés par jour') : t('Abonnés'))}</h2>
                <div className="row" style={{ gap: 8 }}>
                  <Seg label={t('Mesure')} value={metric} onChange={setMetric} options={[['views', t('Vues')], ['followers', t('Abonnés')]]} />
                  <Seg label={t('Lecture')} value={chartMode} onChange={setChartMode} options={[['daily', t('Par jour')], ['total', t('Cumul')]]} />
                </div>
              </div>
              <ViewsChart series={ov.data.series} metric={metric} mode={chartMode} />
            </section>
          )}

          <section className="grid-3" aria-label={t('Par plateforme')}>
            {d.platforms.map(p => (
              <article key={p.platform} className="card pcard">
                <div className="pcard-head">
                  <PlatformLogo platform={p.platform} size={36} />
                  <div className="grow"><h2>{PLATFORM_LABEL[p.platform]}</h2><div className="tiny muted">{p.accounts > 1 ? t('{n} comptes', { n: p.accounts }) : t('{n} compte', { n: p.accounts })} · {can(p.platform, 'countsPosts') ? (p.posts > 1 ? t('{n} publications', { n: p.posts }) : t('{n} publication', { n: p.posts }))
                    : p.posts > 1 ? t('{n} vidéos', { n: p.posts }) : t('{n} vidéo', { n: p.posts })}</div></div>
                  <div style={{ textAlign: 'right' }}><div className="strong">{pct(p.engagement_rate)}</div><div className="tiny muted">{t('engagement')}</div></div>
                </div>
                <div className="tiny muted">{t('Vidéos publiées en {n} j', { n: days })}</div>
                <div className="mgrid">{ALL.map(m => <MetricCell key={m} m={m} row={p} available={p.metrics.includes(m)} />)}</div>
                <PlatformGains gained={gains[p.platform]} share={gainedTotal ? (gains[p.platform]?.views ?? 0) / gainedTotal : null} platform={p.platform} />
              </article>
            ))}
          </section>

          <div className="grid-2">
            <section className="card col" aria-labelledby="t-moments">
              <h2 id="t-moments">{t('Meilleurs moments pour publier')}</h2>
              <Heatmap posts={d.posts} />
            </section>
            <section className="card card-flush" aria-labelledby="t-acc">
              <div className="card-head" style={{ padding: '16px 16px 4px' }}><h2 id="t-acc">{t('Par compte')}</h2></div>
              <div className="listbar" style={{ padding: '8px 16px 0' }}>
                <SearchBox value={acc.input} onChange={acc.setInput} label={t('Rechercher un compte')} />
                <SortControl list={acc} options={ACC_SORTS.map(([v, l]) => [v, t(l)])} />
              </div>
              <LiveCount n={d.accounts.length} what={t('comptes')} />
              {d.accounts.length === 0 && <p className="muted small" style={{ padding: '8px 16px' }}>{t('Aucun compte ne correspond à « {q} ».', { q: acc.q })}</p>}
              <ul className="list list-pad">
                {d.accounts.map(a => (
                  <li key={`${a.platform}-${a.id}`}>
                    <Avatar src={a.avatar_url} name={a.name} platform={a.platform} />
                    <div className="grow">
                      <div className="ellipsis strong">{a.name}</div>
                      <div className="metrics">
                        <span><b>{short(a.views)}</b> {t('vues')}</span>
                        <span><b>{a.posts}</b> {a.posts > 1 ? t('vidéos') : t('vidéo')}</span>
                        <span><b>{pct(a.engagement_rate)}</b></span>
                      </div>
                    </div>
                    <div className="num" style={{ textAlign: 'right' }}>
                      <div className="strong">{a.stats_available ? short(a.followers) : '—'}</div>
                      <div className="tiny">{a.followers_delta != null ? <Delta value={a.followers_delta} /> : <span className="muted">{t('abonnés')}</span>}</div>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          <section className="col" aria-labelledby="t-top">
            <div className="card-head">
              <h2 id="t-top">{t('Vidéos qui marchent')}</h2>
              <div className="row" style={{ gap: 8 }}>
                <select className="select select-sm" aria-label={t('Classer par')} value={sort} onChange={e => setSort(e.target.value as typeof sort)}>
                  <option value="views">{t('Les plus vues')}</option><option value="engagement">{t('Plus d’interactions')}</option>
                  <option value="likes">{t('Plus de j’aime')}</option><option value="comments">{t('Plus commentées')}</option><option value="shares">{t('Plus partagées')}</option>
                </select>
                <Link to="/videos" className="small">{t('Toutes')}</Link>
              </div>
            </div>
            {top.data && top.data.length === 0 && <p className="muted small">{t('Aucune vidéo relevée sur la période.')}</p>}
            <div className="vgrid">
              {(top.data || []).map((v, i) => (
                <Link key={v.id} className="vcard" to={`/videos/${v.id}`}>
                  {v.thumbnail_url && <img className="vthumb" src={v.thumbnail_url} alt="" referrerPolicy="no-referrer" loading="lazy" decoding="async" />}
                  <span className="vrank">#{i + 1}</span>
                  <div className="vcard-body">
                    <div className="ellipsis small strong">{v.title || t('Sans titre')}</div>
                    <div className="tiny muted row-nw" style={{ gap: 6 }}><span aria-hidden="true" className={`dot dot-${v.platform}`} /><span className="ellipsis">{v.account_name}</span></div>
                    <div className="metrics"><span><Icon name="eye" size={13} /> <b>{short(v.views)}</b></span><span><Icon name="heart" size={13} /> <b>{short(v.likes)}</b></span>
                      {v.comments != null && <span><Icon name="comment" size={13} /> <b>{short(v.comments)}</b></span>}
                      {v.shares != null && <span><Icon name="share" size={13} /> <b>{short(v.shares)}</b></span>}</div>
                  </div>
                </Link>
              ))}
            </div>
          </section>

          <p className="tiny muted">
            {t('Chiffres fournis par les API officielles :')} {(Object.entries(d.metrics) as [Platform, Metric[]][]).map(([p, ms]) => `${PLATFORM_LABEL[p]} (${ms.map(m => t(METRIC_LABEL[m]).toLowerCase()).join(', ')})`).join(' · ')}.
            {' '}{t('Les duos et collages ne sont pas fournis par l’API TikTok, ni les partages par l’API YouTube Data.')}
          </p>
        </>
      )}
      {importing && <ExportSheet onClose={() => setImporting(false)} onDone={() => { st.reload(); ov.reload(); top.reload(); funnel.reload() }} />}
    </>
  )
}
