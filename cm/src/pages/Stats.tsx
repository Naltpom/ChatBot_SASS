// Statistiques du périmètre (barre « Afficher » : tout, des groupes ou un compte) sur une période. Calculs et ordre du
// contenu communs avec l'app (core/stats.ts, copie de shared/cm-core) ; ici, la mise en page du site (ordinateur :
// tableau triable, colonnes ; téléphone : listes courtes). Lecture de haut en bas :
//   0. phrase de résumé, alertes (publications en échec, comptes à reconnecter) ;
//   1. 4 chiffres clés, comparés à la période d'avant (même durée) ; écran « première vidéo » s'il n'y a rien ;
//   2. « À retenir » : 2 à 4 phrases tirées des chiffres (meilleure vidéo, meilleur créneau, plateforme qui porte les
//      vues, comptes qui n'ont rien publié) : ce qu'il faut savoir sans lire de tableau ;
//   3. la courbe jour par jour ;
//   4. répartition par plateforme (tableau compact : seuls les chiffres que chaque plateforme fournit) et meilleurs
//      moments pour publier ;
//   5. tableau par groupe ou par compte (recherche et tri par l'API ; 10 lignes puis « voir plus » ; comptes sans
//      publication repliés) : de 2 comptes à des centaines de groupes ; une ligne ouvre ce groupe / ce compte ;
//   6. vidéos qui marchent ;
//   7. replié : exports TikTok Studio (provisoire, en attendant les statistiques de l'API TikTok) et sources.
import { useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PlatformLogo } from '../components/PlatformLogo'
import { GroupAvatar } from '../components/GroupAvatar'
import {
  getAccounts, getFunnel, getOverview, getStats, getVideos, syncAccount, PLATFORM_LABEL,
  type AccountStats, type DetailedStats, type GroupStats, type Metric, type Platform,
} from '../api'
import ViewsChart, { chartTitle, type ChartMetric, type ChartMode } from '../components/ViewsChart'
import { StatsTabs } from '../components/StatsTabs'
import { ExportSheet, FunnelCard, useImportableTikTok } from '../components/TikTokExport'
import { NoAccount } from '../components/NoAccount'
import { Avatar, Delta, Icon, Msg, Seg, Skeleton, type IconName } from '../components/ui'
import { METRIC_LABEL, num, pct, short } from '../format'
import { useLoad, useSession } from '../session'
import { LiveCount, SearchBox, SortControl, SortTh, useListState, type ListState } from '../components/list'
import { locale, t } from '../i18n'
import { can, cmPlatform } from '../platforms'
import { metricWord } from '../core/planning-actions.ts'
import { isOAuth, isPlatform, platformDef } from '../core/platforms.ts'
import {
  BREAKDOWN_PAGE, breakdownMode, DOW, gainsByPlatform, insights, overviewDays, periodText, SLOTS, slotGrid, slotText, splitIdle,
  splitPeriods, sumGained, trend, trendText, viewsWord, type Insight, type SlotGrid, type Tr,
} from '../core/stats.ts'

/** Compte né d'un formulaire de Chapote (émission de podcast) : ses chiffres ne viennent d'aucune API extérieure. */
const byForm = (p: string) => isPlatform(p) && !isOAuth(p)
/** La plateforme fournit-elle ce chiffre ? Plateforme inconnue : oui (rien n'est caché faute de registre). */
const provides = (p: string, m: Metric) => !isPlatform(p) || platformDef(p).metrics.includes(m)

/** Lignes montrées avant « Voir plus » dans le tableau par groupe / par compte. */
const PAGE = BREAKDOWN_PAGE.wide
const tr: Tr = (k, v) => t(k, v)

function Heatmap({ grid, best, empty }: SlotGrid) {
  if (empty) return <p className="muted small">{t('La carte se remplit dès que des vidéos avec des vues sont relevées sur la période.')}</p>
  return (
    <div className="col" style={{ gap: 12 }}>
      {best && <p className="small" style={{ margin: 0 }}>{t('Meilleur créneau :')} <strong>{slotText(tr, best)}</strong> · {t('{n} vues en moyenne.', { n: short(Math.round(best.avg)) })}</p>}
      <div className="heat" role="table" aria-label={t('Vues moyennes par jour et par tranche de 3 heures')}>
        <span />
        {SLOTS.map(s => <span key={s} className="hl" role="columnheader">{s}</span>)}
        {grid.map((row, d) => (
          <div key={d} style={{ display: 'contents' }} role="row">
            <span className="lab" role="rowheader">{t(DOW[d])}</span>
            {row.map((c, s) => (
              <span key={s} role="cell" className="cell" title={c.n ? t('{day} {slot} : {n} vidéo(s), {avg} vues en moyenne', { day: t(DOW[d]), slot: SLOTS[s], n: c.n, avg: short(Math.round(c.avg)) }) : t('{day} {slot} : aucune vidéo', { day: t(DOW[d]), slot: SLOTS[s] })}
                    style={c.n ? { background: `color-mix(in srgb, var(--brand) ${Math.round(100 * c.level)}%, var(--surface-2))` } : undefined}>
                <span className="sr-only">{c.n ? t('{n} vidéo(s), {avg} vues en moyenne', { n: c.n, avg: Math.round(c.avg) }) : t('aucune vidéo')}</span>
              </span>
            ))}
          </div>
        ))}
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Heure de publication dans votre fuseau. Plus la case est foncée, plus les vidéos publiées à ce moment ont été vues.')}</p>
    </div>
  )
}

/** Petite courbe d'une tuile (gains du jour) ; rien sous 3 points. */
function Spark({ values }: { values: (number | null)[] }) {
  const pts = values.map(v => v ?? 0)
  if (pts.filter(v => v).length < 3) return null
  const max = Math.max(...pts), min = Math.min(0, ...pts)
  const W = 100, H = 28
  const d = pts.map((v, i) => `${i ? 'L' : 'M'}${((i / (pts.length - 1)) * W).toFixed(1)},${(H - ((v - min) / (max - min || 1)) * H).toFixed(1)}`).join('')
  return <svg className="kpi-spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true"><path d={d} /></svg>
}

/** Évolution par rapport à la période d'avant (rien si inconnue). */
function Trend({ now, before }: { now: number | null | undefined; before: number | null | undefined }) {
  const r = trend(now, before)
  if (r == null) return null
  return <span className={r > 0.005 ? 'delta-up' : r < -0.005 ? 'delta-down' : 'muted'} title={t('Par rapport à la période d’avant, de même durée')}>{trendText(r, locale())}</span>
}

const INSIGHT_ICON: Record<Insight['kind'], IconName> = { best_video: 'star', best_slot: 'clock', platform_share: 'trend', grower: 'trend', idle: 'info' }
const insightLink = (to?: string) => (!to ? null : to === 'planning' ? '/planning' : to.startsWith('video:') ? `/videos/${to.slice(6)}` : null)

type AccSort = 'views' | 'posts' | 'engagement_rate' | 'followers' | 'followers_delta' | 'likes' | 'name'
const ACC_SORTS: [AccSort, string][] = [['views', 'Vues'], ['followers', 'Abonnés'], ['followers_delta', 'Abonnés gagnés'],
  ['engagement_rate', 'Engagement'], ['posts', 'Publications'], ['likes', 'J’aime'], ['name', 'Nom']]

/** `views` : mot du chiffre des vues de `platforms` (écoutes d'une émission ; plateformes mêlées : vues). `followers`,
 *  `likes` : chiffres que la plateforme fournit (une émission n'a ni abonnés ni j'aime, donc pas d'engagement). */
type Row = {
  key: string; name: string; sub: ReactNode; avatar: ReactNode; r: AccountStats | GroupStats; posts: number; platforms: Platform[]; views: string
  followers: boolean; likes: boolean; open: () => void
}

/** Tableau par groupe ou par compte : tableau sur ordinateur, liste sur téléphone ; 10 lignes puis « voir plus ». */
function Breakdown({ rows, list, by, setBy, hasGroups, total }: {
  rows: Row[]; list: ListState<AccSort>; by: 'groups' | 'accounts'; setBy: (v: 'groups' | 'accounts') => void; hasGroups: boolean; total: number
}) {
  const [limit, setLimit] = useState(PAGE)
  const [showIdle, setShowIdle] = useState(false)
  const { active, idle } = splitIdle(rows)
  const shown = [...active, ...(showIdle || list.q ? idle : [])]
  const visible = shown.slice(0, limit)
  const what = by === 'groups' ? t('groupes') : t('comptes')
  const word = viewsWord(rows.flatMap(x => x.platforms))
  return (
    <section className="card card-flush" aria-labelledby="t-acc">
      <div className="card-head bd-head">
        <h2 id="t-acc">{by === 'groups' ? t('Par groupe') : t('Par compte')} <span className="muted small">{num(total)}</span></h2>
        {hasGroups && <Seg label={t('Détail')} value={by} onChange={v => { setBy(v); setLimit(PAGE) }} options={[['groups', t('Groupes')], ['accounts', t('Comptes')]]} />}
      </div>
      <div className="listbar bd-bar">
        <SearchBox value={list.input} onChange={list.setInput} label={by === 'groups' ? t('Rechercher un groupe') : t('Rechercher un compte')} />
        <span className="only-mobile"><SortControl list={list} options={ACC_SORTS.map(([v, l]) => [v, t(l)])} /></span>
      </div>
      <LiveCount n={shown.length} what={what} />
      {rows.length === 0 && <p className="muted small" style={{ padding: '8px 20px 16px' }}>{t('Rien ne correspond à « {q} ».', { q: list.q })}</p>}
      {rows.length > 0 && (
        <>
          <div className="table-wrap only-desktop">
            <table className="data bd-table">
              <thead><tr>
                <SortTh col="name" list={list}>{by === 'groups' ? t('Groupe') : t('Compte')}</SortTh>
                <SortTh col="followers" list={list} right>{t('Abonnés')}</SortTh>
                <SortTh col="followers_delta" list={list} right>{t('Gagnés')}</SortTh>
                <SortTh col="posts" list={list} right>{t('Publications')}</SortTh>
                <SortTh col="views" list={list} right>{word === 'écoutes' ? t('Écoutes') : t('Vues')}</SortTh>
                <SortTh col="likes" list={list} right>{t('J’aime')}</SortTh>
                <SortTh col="engagement_rate" list={list} right>{t('Engagement')}</SortTh>
              </tr></thead>
              <tbody>
                {visible.map(x => (
                  <tr key={x.key} className={!x.posts ? 'idle' : undefined}>
                    <td>
                      <button type="button" className="bd-name" onClick={x.open} title={by === 'groups' ? t('Afficher ce groupe') : t('Afficher ce compte')}>
                        {x.avatar}<span className="grow" style={{ minWidth: 0 }}><span className="ellipsis strong" style={{ display: 'block' }}>{x.name}</span><span className="tiny muted">{x.sub}</span></span>
                      </button>
                    </td>
                    <td className="r strong">{x.followers && short(x.r.followers)}</td>
                    <td className="r">{x.followers && (x.r.followers_delta != null ? <Delta value={x.r.followers_delta} /> : <span className="muted">—</span>)}</td>
                    <td className="r">{num(x.r.posts)}</td>
                    <td className="r">{short(x.r.views)}{x.views !== word && <span className="tiny muted"> {t(x.views)}</span>}</td>
                    <td className="r">{x.likes && short(x.r.likes)}</td>
                    <td className="r">{x.likes && pct(x.r.engagement_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="list list-pad only-mobile">
            {visible.map(x => (
              <li key={x.key} className={!x.posts ? 'idle' : undefined}>
                <button type="button" className="bd-name" onClick={x.open}>
                  {x.avatar}
                  <span className="grow" style={{ minWidth: 0 }}>
                    <span className="ellipsis strong" style={{ display: 'block' }}>{x.name}</span>
                    <span className="metrics"><span><b>{short(x.r.views)}</b> {t(x.views)}</span><span><b>{num(x.r.posts)}</b> {t('publ.')}</span>{x.likes && <span><b>{pct(x.r.engagement_rate)}</b></span>}</span>
                  </span>
                  {x.followers && (
                    <span className="num" style={{ textAlign: 'right' }}>
                      <span className="strong" style={{ display: 'block' }}>{short(x.r.followers)}</span>
                      <span className="tiny">{x.r.followers_delta != null ? <Delta value={x.r.followers_delta} /> : <span className="muted">{t('abonnés')}</span>}</span>
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
          <div className="bd-foot">
            {shown.length > limit && <button type="button" className="btn btn-sm" onClick={() => setLimit(l => l + PAGE * 3)}>{t('Voir {n} de plus', { n: Math.min(PAGE * 3, shown.length - limit) })}</button>}
            {!list.q && idle.length > 0 && (
              <button type="button" className="linkbtn muted small" aria-expanded={showIdle} onClick={() => setShowIdle(s => !s)}>
                {showIdle ? t('Masquer ceux sans publication') : t('{n} sans publication sur la période', { n: idle.length })}
              </button>
            )}
          </div>
        </>
      )}
    </section>
  )
}

/** Répartition par plateforme : une ligne par plateforme du périmètre, part des vues en barre. */
function PlatformTable({ d, gains, gainedTotal }: { d: DetailedStats; gains: Partial<Record<Platform, { views: number | null; followers: number | null }>>; gainedTotal: number }) {
  const has = (p: DetailedStats['platforms'][number], m: Metric) => p.metrics.includes(m)
  return (
    <ul className="ptable">
      {d.platforms.map(p => {
        const g = gains[p.platform]
        const share = gainedTotal && g?.views != null ? g.views / gainedTotal : null
        const unit = can(p.platform, 'countsPosts') ? (p.posts > 1 ? t('publications') : t('publication')) : (p.posts > 1 ? t('vidéos') : t('vidéo'))
        return (
          <li key={p.platform}>
            <div className="ptable-id">
              <PlatformLogo platform={p.platform} size={28} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div className="strong">{PLATFORM_LABEL[p.platform]}</div>
                <div className="tiny muted">{p.accounts > 1 ? t('{n} comptes', { n: p.accounts }) : t('{n} compte', { n: p.accounts })} · {num(p.posts)} {unit}</div>
              </div>
            </div>
            <div className="ptable-nums">
              <span><b>{has(p, 'followers') ? short(p.followers) : '—'}</b>{p.followers_delta ? <> <Delta value={p.followers_delta} /></> : null}<i>{t('abonnés')}</i></span>
              <span><b>{short(g?.views ?? p.views)}</b><i>{t(metricWord(p.platform, 'views'))}</i></span>
              <span><b>{pct(p.engagement_rate)}</b><i>{t('engagement')}</i></span>
            </div>
            {share != null && <div className="bar" title={t('{n} % des vues de la période', { n: Math.round(100 * share) })}><span style={{ width: `${Math.max(2, Math.round(100 * share))}%`, background: cmPlatform(p.platform)?.color }} /></div>}
          </li>
        )
      })}
    </ul>
  )
}

export default function Stats() {
  const { scope, orgOf, groups, setGroup, setAccount } = useSession()
  const [days, setDays] = useState(30)
  const [sort, setSort] = useState<'views' | 'engagement' | 'likes' | 'comments' | 'shares'>('views')
  const acc = useListState<AccSort>('views', s => (s === 'name' ? 'asc' : 'desc'), 'c')
  const st = useLoad(s => getStats(s, days, { q: acc.q || undefined, sort: acc.sort, order: acc.order }), [days, acc.q, acc.sort, acc.order])
  // Série sur 2 périodes quand c'est possible (1 an au plus) : la seconde pour la courbe, la première pour comparer.
  const ovDays = overviewDays(days)
  const ov = useLoad(s => getOverview(s, ovDays), [ovDays])
  const { current: series, previous } = useMemo(() => splitPeriods(ov.data?.series || [], days), [ov.data, days])
  const [metric, setMetric] = useState<ChartMetric>('views')
  const [chartMode, setChartMode] = useState<ChartMode>('daily')
  const { gains, total: gainedTotal } = useMemo(() => gainsByPlatform(series), [series])
  const viewsNow = sumGained(series, 'views_gained', true)
  const viewsBefore = previous ? sumGained(previous, 'views_gained') : null
  const top = useLoad(s => getVideos(s, { sort, days, limit: 6 }), [sort, days])
  const best = useLoad(s => getVideos(s, { sort: 'views', days, limit: 1 }), [days])
  const funnel = useLoad(s => getFunnel(s, days), [days])
  const importable = useImportableTikTok()
  const [importing, setImporting] = useState(false)
  const d = st.data
  const slots = useMemo(() => slotGrid(d?.posts || []), [d])
  const [syncing, setSyncing] = useState<string | null>(null)
  const [syncMsg, setSyncMsg] = useState('')
  const statGroups = d?.groups || []
  // Par groupe dès qu'il y a 2 groupes dans le périmètre (agences) ; sinon par compte.
  const [byPref, setBy] = useState<'groups' | 'accounts' | null>(null)
  // Recherche en cours : la bascule reste là même si un seul groupe correspond.
  const by = breakdownMode(acc.q ? Math.max(statGroups.length, groups.length) : statGroups.length, byPref)
  const hasGroups = by === 'groups' || breakdownMode(statGroups.length, null) === 'groups'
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
    st.reload(); top.reload(); ov.reload()
  }
  const toTop = () => window.scrollTo({ top: 0, behavior: 'smooth' })
  const rows: Row[] = !d ? [] : by === 'groups'
    ? statGroups.map(g => ({
        key: `g${g.id}`, name: g.name, r: g, posts: g.posts, platforms: g.platforms, views: viewsWord(g.platforms),
        followers: true, likes: true,
        avatar: <GroupAvatar group={{ name: g.name, color: g.color, avatar_url: g.avatar_url, accounts: groups.find(x => x.id === g.id)?.accounts }} size={32} />,
        sub: <>{g.accounts > 1 ? t('{n} comptes', { n: g.accounts }) : t('{n} compte', { n: g.accounts })} · <span className="bd-logos">{g.platforms.map(p => <PlatformLogo key={p} platform={p} size={12} />)}</span></>,
        open: () => { setGroup(g.id); toTop() },
      }))
    : d.accounts.map(a => ({
        key: `${a.platform}-${a.id}`, name: a.name || PLATFORM_LABEL[a.platform], r: a, posts: a.posts, platforms: [a.platform], views: metricWord(a.platform, 'views'),
        followers: provides(a.platform, 'followers'), likes: provides(a.platform, 'likes'),
        avatar: <Avatar src={a.avatar_url} name={a.name} platform={a.platform} />,
        sub: <>{PLATFORM_LABEL[a.platform]}{a.stats_available || !provides(a.platform, 'followers') ? '' : ` · ${t('abonnés non fournis')}`}</>,
        open: () => { setAccount(`${a.platform}:${a.id}`); toTop() },
      }))
  const notes = d ? insights(tr, short, num, { days, top: best.data?.[0], slots, gains, gainedTotal, accounts: d.accounts,
    platformLabel: p => PLATFORM_LABEL[p] }, locale()) : []
  const o = ov.data
  const reconnect = (o?.accounts || []).filter(a => a.needs_reconnect).length
  const summary = d ? periodText(tr, short, days, { posts: d.totals.posts, views: viewsNow ?? d.totals.views, followers_delta: d.totals.followers_delta },
    d.platforms.filter(p => p.posts > 0).length, viewsWord(d.platforms.map(p => p.platform))) : ''
  const showTikTok = importable.length > 0 || !!funnel.data?.totals

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Statistiques')}</h1>
          <p>{d && d.totals.accounts > 0
            ? `${d.totals.accounts > 1 ? t('{n} comptes', { n: d.totals.accounts }) : t('{n} compte', { n: d.totals.accounts })} · ${d.platforms.length > 1 ? t('{n} plateformes', { n: d.platforms.length }) : PLATFORM_LABEL[d.platforms[0]?.platform] ?? ''} · ${t('chiffres relevés plusieurs fois par jour')}`
            : t('Chiffres relevés plusieurs fois par jour, sur les comptes affichés.')}</p>
        </div>
        <div className="row stats-actions" style={{ gap: 8 }}>
          <Seg label={t('Période')} value={days} onChange={setDays} options={[[7, t('{n} j', { n: 7 })], [30, t('{n} j', { n: 30 })], [90, t('{n} j', { n: 90 })], [365, t('1 an')]]} />
          <button type="button" className="btn btn-sm" disabled={syncing !== null} onClick={syncAll} title={t('Actualiser les chiffres')}>
            <Icon name="refresh" size={16} /><span className="hide-sm">{syncing ? t('Actualisation… {progress}', { progress: syncing }) : t('Actualiser')}</span>
          </button>
        </div>
      </div>
      <StatsTabs />
      {syncMsg && <Msg>{syncMsg}</Msg>}
      {st.error && <Msg kind="err">{st.error}</Msg>}
      {!d && st.loading && <div className="kpis"><Skeleton h={112} n={4} /></div>}
      {d && d.totals.accounts === 0 && (
        <NoAccount title={t('Connectez un compte pour voir ses chiffres')} icon="chart">
          {t('Abonnés, vues et publications de vos comptes TikTok, YouTube, Instagram, Threads et Facebook, relevés plusieurs fois par jour.')}
        </NoAccount>
      )}
      {d && d.totals.accounts > 0 && (
        <>
          <p className="stats-summary">{summary}</p>
          {(ov.data?.totals.failed_recent || 0) > 0 && (
            <Msg kind="err">{ov.data!.totals.failed_recent > 1 ? t('{n} publications en échec ces 7 derniers jours.', { n: ov.data!.totals.failed_recent }) : t('{n} publication en échec ces 7 derniers jours.', { n: ov.data!.totals.failed_recent })} <Link to="/planning">{t('Voir le planning')}</Link></Msg>
          )}

          {reconnect > 0 && (
            <Msg kind="err">{reconnect > 1 ? t('{n} comptes à reconnecter : leurs chiffres ne sont plus relevés.', { n: reconnect }) : t('{n} compte à reconnecter : ses chiffres ne sont plus relevés.', { n: reconnect })} <Link to="/comptes">{t('Ouvrir Comptes')}</Link></Msg>
          )}

          <section className="kpis" aria-label={t('Chiffres clés')}>
            <div className="kpi">
              <div className="kpi-label">{t('Vues')}<Trend now={viewsNow} before={viewsBefore} /></div>
              <div className="kpi-value">{short(viewsNow)}</div>
              <div className="kpi-sub">{t('faites en {n} j, toutes vidéos', { n: days })}</div>
              <Spark values={series.slice(1).map(p => p.views_gained)} />
            </div>
            <div className="kpi">
              <div className="kpi-label">{t('Abonnés')}{d.totals.followers_delta != null && <Delta value={d.totals.followers_delta} />}</div>
              <div className="kpi-value">{short(d.totals.followers)}</div>
              <div className="kpi-sub">{d.totals.followers_delta != null ? t('{n} sur la période', { n: (d.totals.followers_delta > 0 ? '+' : '') + num(d.totals.followers_delta) }) : t('dernier relevé')}</div>
              <Spark values={series.slice(1).map(p => p.followers_gained)} />
            </div>
            <div className="kpi">
              <div className="kpi-label">{t('Engagement')}</div>
              <div className="kpi-value">{pct(d.totals.engagement_rate)}</div>
              <div className="kpi-sub">{t('{n} interactions', { n: short(d.totals.interactions) })} · {t('{n} j’aime', { n: short(d.totals.likes) })}</div>
            </div>
            <div className="kpi">
              <div className="kpi-label">{t('Publications')}</div>
              <div className="kpi-value">{num(d.totals.posts)}</div>
              <div className="kpi-sub">{d.totals.posts && d.totals.views != null ? t('{n} vues en moyenne', { n: short(Math.round(d.totals.views / d.totals.posts)) }) : t('en {n} j', { n: days })}</div>
              {o && (o.totals.upcoming > 0 || o.totals.failed_recent > 0) && (
                <Link to="/planning" className="kpi-foot">
                  {o.totals.upcoming > 1 ? t('{n} programmées', { n: o.totals.upcoming }) : t('{n} programmée', { n: o.totals.upcoming })}
                  {o.totals.failed_recent > 0 && <span className="delta-down"> · {o.totals.failed_recent > 1 ? t('{n} en échec', { n: o.totals.failed_recent }) : t('{n} en échec', { n: o.totals.failed_recent })}</span>}
                </Link>
              )}
            </div>
          </section>

          {!d.totals.posts && (
            <section className="card empty-cta">
              <div className="grow">
                <h2>{t('Vos chiffres arrivent avec la première vidéo')}</h2>
                <p className="small muted" style={{ margin: '4px 0 0' }}>{t('Ici : les vidéos qui marchent, la part de chaque réseau, les meilleurs moments pour publier. Les chiffres arrivent quelques heures après la publication.')}</p>
              </div>
              <Link to="/nouvelle" className="btn btn-primary btn-sm"><Icon name="plus" size={16} />{t('Planifier une vidéo')}</Link>
            </section>
          )}

          {notes.length > 0 && (
            <section className="card insights" aria-labelledby="t-retenir">
              <h2 id="t-retenir">{t('À retenir')}</h2>
              <ul>
                {notes.map(n => {
                  const to = insightLink(n.to)
                  return (
                    <li key={n.kind}>
                      <span className="ins-ic" aria-hidden="true"><Icon name={INSIGHT_ICON[n.kind]} size={16} /></span>
                      <span className="grow">{n.parts.map((x, i) => (x.strong ? <strong key={i}>{x.text}</strong> : <span key={i}>{x.text}</span>))}</span>
                      {to && <Link to={to} className="ins-go" aria-label={t('Voir')}><Icon name="right" size={16} /></Link>}
                    </li>
                  )
                })}
              </ul>
            </section>
          )}

          {ov.data && (
            <section className="card col" aria-labelledby="t-courbe">
              <div className="card-head">
                <h2 id="t-courbe">{chartTitle(metric, chartMode)}</h2>
                <div className="row" style={{ gap: 8 }}>
                  <Seg label={t('Mesure')} value={metric} onChange={setMetric} options={[['views', t('Vues')], ['followers', t('Abonnés')], ['posts', t('Vidéos publiées')]]} />
                  <Seg label={t('Lecture')} value={chartMode} onChange={setChartMode} options={[['daily', t('Par jour')], ['total', t('Cumul')]]} />
                </div>
              </div>
              <ViewsChart series={series} metric={metric} mode={chartMode} />
            </section>
          )}

          <div className={d.platforms.length > 1 ? 'grid-2 stats-split' : 'col'}>
            {d.platforms.length > 1 && (
              <section className="card col" aria-labelledby="t-plat">
                <h2 id="t-plat">{t('Par plateforme')}</h2>
                <PlatformTable d={d} gains={gains} gainedTotal={gainedTotal} />
              </section>
            )}
            <section className="card col" aria-labelledby="t-moments">
              <h2 id="t-moments">{t('Meilleurs moments pour publier')}</h2>
              <Heatmap {...slots} />
            </section>
          </div>

          {(d.totals.accounts > 1 || acc.q) && <Breakdown rows={rows} list={acc} by={by} setBy={setBy} hasGroups={hasGroups} total={by === 'groups' ? statGroups.length : d.accounts.length} />}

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
            <div className="hscroll">
              {(top.data || []).map((v, i) => (
                <Link key={v.id} className="vcard" to={`/videos/${v.id}`}>
                  {v.thumbnail_url && <img className="vthumb" src={v.thumbnail_url} alt="" referrerPolicy="no-referrer" loading="lazy" decoding="async" />}
                  <span className="vrank">#{i + 1}</span>
                  <div className="vcard-body">
                    <div className="ellipsis small strong">{v.title || t('Sans titre')}</div>
                    <div className="tiny muted row-nw" style={{ gap: 6 }}><span aria-hidden="true" className={`dot dot-${v.platform}`} /><span className="ellipsis">{v.account_name}</span></div>
                    <div className="metrics"><span><Icon name="eye" size={13} /> <b>{short(v.views)}</b></span><span><Icon name="heart" size={13} /> <b>{short(v.likes)}</b></span>
                      {v.comments != null && <span><Icon name="comment" size={13} /> <b>{short(v.comments)}</b></span>}</div>
                  </div>
                </Link>
              ))}
            </div>
          </section>

          {showTikTok && (
            <details className="card fold">
              <summary>
                <PlatformLogo platform="tiktok" size={18} />
                <span className="grow"><span className="strong">{t('Exports TikTok Studio')}</span> <span className="chip-soft">{t('provisoire')}</span>
                  <span className="tiny muted" style={{ display: 'block' }}>{t('Visites du profil et spectateurs, en attendant les statistiques de l’API TikTok.')}</span></span>
                <Icon name="down" size={16} />
              </summary>
              {funnel.data && <FunnelCard data={funnel.data} onImport={importable.length ? () => setImporting(true) : null} />}
            </details>
          )}

          <details className="fold-plain">
            <summary className="tiny muted">{t('D’où viennent ces chiffres ?')}</summary>
            <p className="tiny muted">
              {t('Chiffres fournis par les API officielles :')} {(Object.entries(d.metrics) as [Platform, Metric[]][]).filter(([p]) => !byForm(p)).map(([p, ms]) => `${PLATFORM_LABEL[p]} (${ms.map(m => t(METRIC_LABEL[m]).toLowerCase()).join(', ')})`).join(' · ')}.
              {' '}{t('Les duos et collages ne sont pas fournis par l’API TikTok, ni les partages par l’API YouTube Data.')}
              {' '}{t('Vues : vues faites chaque jour, toutes vidéos confondues ; engagement et publications : vidéos publiées sur la période.')}
              {/* Une émission de podcast n'a pas d'API de statistiques : ses écoutes sont celles que compte son flux. */}
              {d.platforms.some(p => byForm(p.platform)) && <>{' '}{t('Écoutes des podcasts : comptées par Chapote sur le flux de l’émission, une par personne et par épisode sur 24 h, robots exclus.')}</>}
            </p>
          </details>
        </>
      )}
      {importing && <ExportSheet onClose={() => setImporting(false)} onDone={() => { st.reload(); ov.reload(); top.reload(); funnel.reload() }} />}
    </>
  )
}
