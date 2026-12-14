// Clip Maker → Nouveau, source YouTube : thèmes sur une ligne, filtres repliés derrière des puces à chevron, légende puis
// résultats (grille sur ordinateur) ; une vidéo qui a déjà un projet le signale, avec un lien vers lui.
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { errorText, useAdmin } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { useChangedOrMount, useNow } from '../../../lib/hooks'
import { THEMES, fmtCount, fmtTime, type Lang } from '../../../core/apps/clip/jobs/clip.ts'
import { REGION_LABEL, STATUS_PILL, searchPlan, videoKey, type Current, type Filters, type Region } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import * as api from '../api'
import type { JobSummary, SearchItem, SearchQuery } from '../api'
import { CLIP_ROOT, relTime } from './home-parts'
import type { Pick } from './StartSheet'

type SetFilter = <K extends keyof Filters>(k: K, v: Filters[K]) => void

/** Projets de la personne par vidéo YouTube, pour signaler les résultats déjà découpés. */
function useProjects() {
  const run = useAdmin()
  const [projects, setProjects] = useState<Map<string, JobSummary>>(new Map())
  useEffect(() => {
    run(api.listJobs).then(r => setProjects(new Map(r.items.filter(j => j.url || j.video_id).map(j => [videoKey(j.url, j.video_id), j])))).catch(() => {})
  }, [run])
  return projects
}

export default function YouTubePanel({ side, current, onCurrent, filters, setFilter, blocked, onPick }: {
  /** Haut du panneau de gauche (lien, sources), posé au-dessus des thèmes. */
  side: ReactNode
  current: Current; onCurrent: (c: Current) => void
  filters: Filters; setFilter: SetFilter
  blocked: boolean
  onPick: (p: Pick) => void
}) {
  const run = useAdmin()
  const projects = useProjects()
  const now = useNow(60000)
  const [items, setItems] = useState<SearchItem[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const searchChanged = useChangedOrMount(current, filters, run)
  if (searchChanged) { setLoading(true); setErr(''); setItems(null) }
  useEffect(() => {
    let off = false
    const plan = searchPlan(current, filters)
    const fetch = plan.kind === 'search' ? () => api.search(plan.query) : () => api.trending(plan.region, plan.category, plan.longOnly)
    run(fetch).then(r => { if (!off) setItems(r.items) }).catch(e => { if (!off) setErr(errorText(e)) }).finally(() => { if (!off) setLoading(false) })
    return () => { off = true }
  }, [current, filters, run])

  const theme = 'theme' in current ? current.theme : null
  const isTrend = theme === 'trend'
  const themeLabel = 'q' in current ? t('« {q} »', { q: current.q }) : t(THEMES.find(x => x.id === current.theme)?.label ?? '')
  return (
    <>
      <aside className="pc-new-side">
        {side}
        <div className="pc-themes" role="group" aria-label={t('Thèmes')}>
          {THEMES.map(th => (
            <button key={th.id} type="button" className="chip" aria-pressed={theme === th.id} onClick={() => onCurrent({ theme: th.id })}>{t(th.label)}</button>
          ))}
        </div>
        <SearchFilters current={current} f={filters} setFilter={setFilter} />
      </aside>
      <div className="pc-new-main">
        <p className="small muted pc-legend">{isTrend
          ? t('{label} · vidéos populaires du moment ({region}), toutes licences : vérifiez-la avant de publier.', { label: themeLabel, region: t(REGION_LABEL[filters.region]) })
          : t('{label} · les plus vues', { label: themeLabel })}</p>
        {err && <Msg kind="err">{err}</Msg>}
        {loading && <div className="pc-vgrid"><Skeleton h={92} n={6} /></div>}
        {!loading && items && (items.length
          ? <ul className="pc-vgrid" aria-label={t('Résultats')}>
              {items.map(it => <ResultCard key={it.id} it={it} job={projects.get(videoKey(it.url, it.id))} trend={isTrend} blocked={blocked} now={now} onPick={onPick} />)}
            </ul>
          : <Empty title={t('Aucun résultat')} icon="search">
              {!isTrend && filters.cc
                ? <><p>{t('Peu de vidéos sont en Creative Commons : retirez ce filtre ou élargissez la date.')}</p>
                    <button type="button" className="btn" onClick={() => setFilter('cc', false)}>{t('Toutes les licences')}</button></>
                : <p>{t('Essayez un autre sujet ou un autre thème.')}</p>}
            </Empty>)}
      </div>
    </>
  )
}

function ResultCard({ it, job, trend, blocked, now, onPick }: {
  it: SearchItem; job?: JobSummary; trend: boolean; blocked: boolean; now: number; onPick: (p: Pick) => void
}) {
  return (
    <li className="pc-vcard">
      <button type="button" className="pc-vcard-main" disabled={blocked} onClick={() => onPick({ kind: 'url', url: it.url, item: it })}>
        <span className="pc-thumb">
          <img src={it.thumbnail} alt="" loading="lazy" />{it.duration != null && <span className="pc-dur">{fmtTime(it.duration)}</span>}
        </span>
        <span className="pc-vcard-text">
          <span className="strong pc-clamp2">{it.title}</span>
          <span className="small muted ellipsis">{it.channel}</span>
          <span className="tiny muted">{t('{n} vues', { n: fmtCount(it.views) })}{it.published_at ? ` · ${relTime(Date.parse(it.published_at), now)}` : ''}
            {it.license && trend && <span className="pc-cc">CC</span>}</span>
        </span>
      </button>
      {job && (
        <Link className="pc-has-job" to={`${CLIP_ROOT}/${job.id}`}>
          <Icon name="layers" size={13} />
          {job.done
            ? (job.done > 1
              ? t('Déjà un projet · {status} · {n} clips', { status: t(STATUS_PILL[job.status]?.label ?? job.status), n: job.done })
              : t('Déjà un projet · {status} · 1 clip', { status: t(STATUS_PILL[job.status]?.label ?? job.status) }))
            : t('Déjà un projet · {status}', { status: t(STATUS_PILL[job.status]?.label ?? job.status) })}
        </Link>
      )}
    </li>
  )
}

/** Filtres repliés : une puce par filtre, le choix s'ouvre dans la liste native ; libellé visible sur ordinateur. */
function SearchFilters({ current, f, setFilter }: { current: Current; f: Filters; setFilter: SetFilter }) {
  const theme = 'theme' in current ? current.theme : null
  const isTrend = theme === 'trend'
  return (
    <div className="pc-filters" role="group" aria-label={t('Filtres')}>
      {isTrend && (
        <FilterPick label={t('Pays')} value={f.region} onChange={v => setFilter('region', v as Region)}
                    options={(Object.keys(REGION_LABEL) as Region[]).map(r => [r, t(REGION_LABEL[r])])} />
      )}
      {!isTrend && theme && (
        <FilterPick label={t('Langue')} value={f.lang} onChange={v => setFilter('lang', v as Lang)} options={[['fr', t('Français')], ['world', t('Monde (anglais)')]]} />
      )}
      {!isTrend && (
        <FilterPick label={t('Licence')} value={f.cc ? 'cc' : 'all'} onChange={v => setFilter('cc', v === 'cc')}
                    options={[['cc', t('Creative Commons')], ['all', t('Toutes licences')]]} />
      )}
      {!isTrend && 'q' in current && (
        <FilterPick label={t('Tri')} value={f.sort} onChange={v => setFilter('sort', v as SearchQuery['sort'])}
                    options={[['views', t('Plus vues')], ['relevance', t('Pertinence')], ['date', t('Plus récentes')]]} />
      )}
      <FilterPick label={t('Durée')} value={f.duration} onChange={v => setFilter('duration', v as SearchQuery['duration'])}
                  options={[['any', isTrend ? t('Plus de 4 min') : t('Toutes durées')], ['medium', t('4 à 20 min')], ['long', t('Plus de 20 min')], ['short', t('Moins de 4 min')]]} />
      {!isTrend && (
        <FilterPick label={t('Date de mise en ligne')} value={f.upload} onChange={v => setFilter('upload', v as SearchQuery['upload'])}
                    options={[['any', theme ? t('Cette semaine') : t('Toutes dates')], ['today', t('Aujourd’hui')], ['week', t('Cette semaine')],
                              ['month', t('Ce mois-ci')], ['year', t('Cette année')]]} />
      )}
    </div>
  )
}

function FilterPick({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <label className="pc-pick">
      <span className="pc-pick-label">{label}</span>
      <select value={value} onChange={e => onChange(e.target.value)}>
        {options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <Icon name="down" size={14} />
    </label>
  )
}
