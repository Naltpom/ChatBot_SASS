// Statistiques du périmètre (barre « Afficher » : tout, des groupes ou un compte) sur une période. Lecture de haut en bas :
//   1. 4 chiffres clés, comparés à la période d'avant (même durée) ;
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
  type AccountStats, type DetailedStats, type GroupStats, type Metric, type Platform, type SeriesPoint, type Video,
} from '../api'
import ViewsChart, { type ChartMode } from '../components/ViewsChart'
import { StatsTabs } from '../components/StatsTabs'
import { ExportSheet, FunnelCard, useImportableTikTok } from '../components/TikTokExport'
import { NoAccount } from '../components/NoAccount'
import { Avatar, Delta, Icon, Msg, Seg, Skeleton } from '../components/ui'
import { METRIC_LABEL, num, pct, short } from '../format'
import { useLoad, useSession } from '../session'
import { LiveCount, SearchBox, SortControl, SortTh, useListState, type ListState } from '../components/list'
import { locale, t } from '../i18n'
import { can, cmPlatform } from '../platforms'

const SLOTS = ['0h', '3h', '6h', '9h', '12h', '15h', '18h', '21h']
const DOW = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim']
const DAY_NAMES = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
/** Lignes montrées avant « Voir plus » dans le tableau par groupe / par compte. */
const PAGE = 10

type Cell = { n: number; views: number }
type Slot = { d: number; s: number; avg: number }

/** Vues moyennes par jour × tranche de 3 h (heure locale), et le meilleur créneau (au moins 2 vidéos, sinon le seul). */
function slotGrid(posts: DetailedStats['posts']) {
  const grid: Cell[][] = Array.from({ length: 7 }, () => Array.from({ length: 8 }, () => ({ n: 0, views: 0 })))
  let all = 0, count = 0
  for (const p of posts) {
    if (p.views == null) continue
    const d = new Date(p.published_at)
    const c = grid[(d.getDay() + 6) % 7][Math.floor(d.getHours() / 3)]
    c.n++; c.views += p.views; all += p.views; count++
  }
  let best: Slot | null = null
  const minN = count >= 10 ? 2 : 1
  grid.forEach((row, d) => row.forEach((c, s) => {
    if (c.n >= minN && (!best || c.views / c.n > best.avg)) best = { d, s, avg: c.views / c.n }
  }))
  return { grid, best: best as Slot | null, mean: count ? all / count : 0, count }
}

function Heatmap({ grid, best }: ReturnType<typeof slotGrid>) {
  const avgs = grid.flat().filter(c => c.n).map(c => c.views / c.n)
  const max = Math.max(1, ...avgs)
  if (!avgs.length) return <p className="muted small">{t('La carte se remplit dès que des vidéos avec des vues sont relevées sur la période.')}</p>
  return (
    <div className="col" style={{ gap: 12 }}>
      {best && <p className="small" style={{ margin: 0 }}>{t('Meilleur créneau :')} <strong>{t('{day} entre {from} h et {to} h', { day: t(DAY_NAMES[best.d]), from: best.s * 3, to: best.s * 3 + 3 })}</strong> · {t('{n} vues en moyenne.', { n: short(Math.round(best.avg)) })}</p>}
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

/** Évolution par rapport à la période d'avant, en % (rien si inconnue ou nulle avant). */
function Trend({ now, before }: { now: number | null | undefined; before: number | null | undefined }) {
  if (now == null || !before) return null
  const r = (now - before) / Math.abs(before)
  const txt = `${r > 0 ? '+' : ''}${(r * 100).toLocaleString(locale(), { maximumFractionDigits: Math.abs(r) < 0.1 ? 1 : 0 })} %`
  return <span className={r > 0.005 ? 'delta-up' : r < -0.005 ? 'delta-down' : 'muted'} title={t('Par rapport à la période d’avant, de même durée')}>{txt}</span>
}

const sum = (pts: SeriesPoint[], f: 'views_gained' | 'followers_gained') => {
  let total: number | null = null
  for (const p of pts) if (p[f] != null) total = (total ?? 0) + (p[f] as number)
  return total
}

type Insight = { icon: 'trend' | 'clock' | 'star' | 'video' | 'info'; text: ReactNode; to?: string }

function insights({ d, top, slots, gains, gainedTotal, days }: {
  d: DetailedStats; top: Video[] | null; slots: ReturnType<typeof slotGrid>
  gains: Partial<Record<Platform, { views: number | null }>>; gainedTotal: number; days: number
}): Insight[] {
  const out: Insight[] = []
  const v = top?.[0]
  if (v && v.views) out.push({ icon: 'star', to: `/videos/${v.id}`,
    text: <>{t('Meilleure vidéo :')} <strong>« {v.title || t('Sans titre')} »</strong> {t('({account}), {n} vues.', { account: v.account_name || PLATFORM_LABEL[v.platform], n: short(v.views) })}</> })
  if (slots.best && slots.mean > 0 && slots.count >= 6) {
    const x = slots.best.avg / slots.mean
    if (x >= 1.3) out.push({ icon: 'clock', text: <>{t('Publiées le')} <strong>{t('{day} entre {from} h et {to} h', { day: t(DAY_NAMES[slots.best.d]), from: slots.best.s * 3, to: slots.best.s * 3 + 3 })}</strong>, {t('vos vidéos font {x} fois plus de vues que la moyenne.', { x: x.toLocaleString(locale(), { maximumFractionDigits: 1 }) })}</> })
  }
  const shares = (Object.entries(gains) as [Platform, { views: number | null }][]).filter(([, g]) => g.views).sort((a, b) => (b[1].views ?? 0) - (a[1].views ?? 0))
  if (shares.length >= 2 && gainedTotal > 0) {
    const [p, g] = shares[0]
    const share = (g.views ?? 0) / gainedTotal
    if (share >= 0.4) out.push({ icon: 'trend', text: <><strong>{PLATFORM_LABEL[p]}</strong> {t('fait {p} de vos vues sur la période.', { p: `${Math.round(share * 100)} %` })}</> })
  }
  const grower = [...d.accounts].filter(a => (a.followers_delta ?? 0) > 0).sort((a, b) => (b.followers_delta ?? 0) - (a.followers_delta ?? 0))[0]
  if (grower && d.accounts.length > 1) out.push({ icon: 'trend', text: <>{t('Plus forte progression :')} <strong>{grower.name}</strong>, {t('{n} abonnés.', { n: `+${num(grower.followers_delta)}` })}</> })
  const idle = d.accounts.filter(a => !a.posts).length
  if (idle && d.totals.accounts > 1) out.push({ icon: 'info', to: '/planning',
    text: idle > 1 ? t('{n} comptes n’ont rien publié en {d} jours.', { n: idle, d: days }) : t('{n} compte n’a rien publié en {d} jours.', { n: idle, d: days }) })
  return out.slice(0, 4)
}

type AccSort = 'views' | 'posts' | 'engagement_rate' | 'followers' | 'followers_delta' | 'likes' | 'name'
const ACC_SORTS: [AccSort, string][] = [['views', 'Vues'], ['followers', 'Abonnés'], ['followers_delta', 'Abonnés gagnés'],
  ['engagement_rate', 'Engagement'], ['posts', 'Publications'], ['likes', 'J’aime'], ['name', 'Nom']]

type Row = { key: string; name: string; sub: ReactNode; avatar: ReactNode; r: AccountStats | GroupStats; idle: boolean; open: () => void }

/** Tableau par groupe ou par compte : tableau sur ordinateur, liste sur téléphone ; 10 lignes puis « voir plus ». */
function Breakdown({ rows, list, by, setBy, hasGroups, total }: {
  rows: Row[]; list: ListState<AccSort>; by: 'groups' | 'accounts'; setBy: (v: 'groups' | 'accounts') => void; hasGroups: boolean; total: number
}) {
  const [limit, setLimit] = useState(PAGE)
  const [showIdle, setShowIdle] = useState(false)
  const active = rows.filter(r => !r.idle)
  const idle = rows.filter(r => r.idle)
  const shown = [...active, ...(showIdle || list.q ? idle : [])]
  const visible = shown.slice(0, limit)
  const what = by === 'groups' ? t('groupes') : t('comptes')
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
                <SortTh col="views" list={list} right>{t('Vues')}</SortTh>
                <SortTh col="likes" list={list} right>{t('J’aime')}</SortTh>
                <SortTh col="engagement_rate" list={list} right>{t('Engagement')}</SortTh>
              </tr></thead>
              <tbody>
                {visible.map(x => (
                  <tr key={x.key} className={x.idle ? 'idle' : undefined}>
                    <td>
                      <button type="button" className="bd-name" onClick={x.open} title={by === 'groups' ? t('Afficher ce groupe') : t('Afficher ce compte')}>
                        {x.avatar}<span className="grow" style={{ minWidth: 0 }}><span className="ellipsis strong" style={{ display: 'block' }}>{x.name}</span><span className="tiny muted">{x.sub}</span></span>
                      </button>
                    </td>
                    <td className="r strong">{short(x.r.followers)}</td>
                    <td className="r">{x.r.followers_delta != null ? <Delta value={x.r.followers_delta} /> : <span className="muted">—</span>}</td>
                    <td className="r">{num(x.r.posts)}</td>
                    <td className="r">{short(x.r.views)}</td>
                    <td className="r">{short(x.r.likes)}</td>
                    <td className="r">{pct(x.r.engagement_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="list list-pad only-mobile">
            {visible.map(x => (
              <li key={x.key} className={x.idle ? 'idle' : undefined}>
                <button type="button" className="bd-name" onClick={x.open}>
                  {x.avatar}
                  <span className="grow" style={{ minWidth: 0 }}>
                    <span className="ellipsis strong" style={{ display: 'block' }}>{x.name}</span>
                    <span className="metrics"><span><b>{short(x.r.views)}</b> {t('vues')}</span><span><b>{num(x.r.posts)}</b> {t('publ.')}</span><span><b>{pct(x.r.engagement_rate)}</b></span></span>
                  </span>
                  <span className="num" style={{ textAlign: 'right' }}>
                    <span className="strong" style={{ display: 'block' }}>{short(x.r.followers)}</span>
                    <span className="tiny">{x.r.followers_delta != null ? <Delta value={x.r.followers_delta} /> : <span className="muted">{t('abonnés')}</span>}</span>
                  </span>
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
              <span><b>{short(g?.views ?? p.views)}</b><i>{t('vues')}</i></span>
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
  // Série sur 2 périodes quand c'est possible (1 an au plus) : la seconde moitié pour la courbe, la première pour comparer.
  const ovDays = days * 2 <= 365 ? days * 2 : days
  const ov = useLoad(s => getOverview(s, ovDays), [ovDays])
  const series = useMemo(() => (ov.data?.series || []).slice(-(days + 1)), [ov.data, days])
  const before = useMemo(() => (ovDays > days ? (ov.data?.series || []).slice(-(2 * days + 1), -(days + 1)).slice(1) : []), [ov.data, days, ovDays])
  const [metric, setMetric] = useState<'views' | 'followers'>('views')
  const [chartMode, setChartMode] = useState<ChartMode>('daily')
  // Gains de la période par plateforme (somme des gains du jour, compte par compte) : vues faites et abonnés gagnés.
  const gains = useMemo(() => {
    const out: Partial<Record<Platform, { views: number | null; followers: number | null }>> = {}
    for (const pt of series.slice(1)) {
      for (const [p, v] of Object.entries(pt.by_platform) as [Platform, NonNullable<typeof pt.by_platform[Platform]>][]) {
        const g = out[p] ??= { views: null, followers: null }
        if (v.views_gained != null) g.views = (g.views ?? 0) + v.views_gained
        if (v.followers_gained != null) g.followers = (g.followers ?? 0) + v.followers_gained
      }
    }
    return out
  }, [series])
  const gainedTotal = Object.values(gains).reduce((s, g) => s + (g?.views ?? 0), 0)
  const viewsNow = sum(series.slice(1), 'views_gained')
  const viewsBefore = before.length ? sum(before, 'views_gained') : null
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
  const hasGroups = statGroups.length >= 2 || (acc.q !== '' && (groups?.length || 0) >= 2)
  const [byPref, setBy] = useState<'groups' | 'accounts' | null>(null)
  const by = hasGroups ? (byPref ?? 'groups') : 'accounts'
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
        key: `g${g.id}`, name: g.name, r: g, idle: !g.posts,
        avatar: <GroupAvatar group={{ name: g.name, color: g.color, avatar_url: g.avatar_url, accounts: groups.find(x => x.id === g.id)?.accounts }} size={32} />,
        sub: <>{g.accounts > 1 ? t('{n} comptes', { n: g.accounts }) : t('{n} compte', { n: g.accounts })} · <span className="bd-logos">{g.platforms.map(p => <PlatformLogo key={p} platform={p} size={12} />)}</span></>,
        open: () => { setGroup(g.id); toTop() },
      }))
    : d.accounts.map(a => ({
        key: `${a.platform}-${a.id}`, name: a.name || PLATFORM_LABEL[a.platform], r: a, idle: !a.posts,
        avatar: <Avatar src={a.avatar_url} name={a.name} platform={a.platform} />,
        sub: <>{PLATFORM_LABEL[a.platform]}{a.stats_available ? '' : ` · ${t('abonnés non fournis')}`}</>,
        open: () => { setAccount(`${a.platform}:${a.id}`); toTop() },
      }))
  const notes = d ? insights({ d, top: best.data, slots, gains, gainedTotal, days }) : []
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
          {(ov.data?.totals.failed_recent || 0) > 0 && (
            <Msg kind="err">{ov.data!.totals.failed_recent > 1 ? t('{n} publications en échec ces 7 derniers jours.', { n: ov.data!.totals.failed_recent }) : t('{n} publication en échec ces 7 derniers jours.', { n: ov.data!.totals.failed_recent })} <Link to="/planning">{t('Voir le planning')}</Link></Msg>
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
            </div>
          </section>

          {notes.length > 0 && (
            <section className="card insights" aria-labelledby="t-retenir">
              <h2 id="t-retenir">{t('À retenir')}</h2>
              <ul>
                {notes.map((n, i) => (
                  <li key={i}>
                    <span className="ins-ic" aria-hidden="true"><Icon name={n.icon} size={16} /></span>
                    <span className="grow">{n.text}</span>
                    {n.to && <Link to={n.to} className="ins-go" aria-label={t('Voir')}><Icon name="right" size={16} /></Link>}
                  </li>
                ))}
              </ul>
            </section>
          )}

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
              {t('Chiffres fournis par les API officielles :')} {(Object.entries(d.metrics) as [Platform, Metric[]][]).map(([p, ms]) => `${PLATFORM_LABEL[p]} (${ms.map(m => t(METRIC_LABEL[m]).toLowerCase()).join(', ')})`).join(' · ')}.
              {' '}{t('Les duos et collages ne sont pas fournis par l’API TikTok, ni les partages par l’API YouTube Data.')}
              {' '}{t('Vues : vues faites chaque jour, toutes vidéos confondues ; engagement et publications : vidéos publiées sur la période.')}
            </p>
          </details>
        </>
      )}
      {importing && <ExportSheet onClose={() => setImporting(false)} onDone={() => { st.reload(); ov.reload(); top.reload(); funnel.reload() }} />}
    </>
  )
}
