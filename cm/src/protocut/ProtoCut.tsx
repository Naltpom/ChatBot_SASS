// Clip Maker (/clip-maker, app Clip) : une vidéo longue → des clips verticaux sous-titrés.
// Rubriques selon les droits (core/clip-access.ts), choisies par le menu de Clip de la coque (`?onglet=`) : « Nouveau »
// (fichier importé, chaîne Twitch ; avec « recherche et liens », recherche YouTube triée par vues, Creative Commons par défaut,
// tendances et lien collé), « Projets » (ceux de la personne), « Réglages » pour les admins de CM (Settings.tsx). La page
// d'un projet est ProtoCutJob.tsx. Prototype pour des démos : textes en français seulement.
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { Icon, Msg, Sheet, Skeleton } from '../components/ui'
import { Pill, Progress, errorText, useAdmin } from '../pages/admin/shared'
import { APPS } from '../core/apps.ts'
import { useSession } from '../session'
import { useChangedOrMount } from '../hooks'
import * as api from './api'
import type { JobSummary, LaunchSettings, Options, SearchItem, SearchQuery, Source } from './api'
import { STEPS, THEMES, ago, modelOption, type Lang, busy, fmtCount, fmtSize, fmtTime, looksLikeUrl, originLabel } from '../core/clip.ts'
import {
  REGION_LABEL, STATUS_PILL, launchMode, launchOptions, listPollActive, optionsOf, parseCurrent,
  parseFilters, publicationParts, searchPlan, videoKey, type Current, type Region,
} from '../core/clip-jobs.ts'
import {
  CLIP_ERROR, canLaunch, canUseSource, claudeReady, clipErrorCode, clipRights, clipTabOf, isAdminSettings, quotaLines,
  sourceTooLong, type ClipRights, type QuotaLine,
} from '../core/clip-access.ts'
import { Heatmap, OptionsForm, SourceCard, useAutoSchedule, usePoll } from './parts'
import SettingsTab from './Settings'
import Twitch from './Twitch'
import './protocut.css'
import '../pages/settings/notifications.css'   // interrupteur .nt-switch

const CLIP_ROOT = APPS.clip.siteHome
const fill = (text: string, vars: Record<string, string | number>) => text.replaceAll(/\{(\w+)\}/g, (m, k) => k in vars ? String(vars[k]) : m)

/** Réglages du lancement, droits et limites (GET /settings), relus à chaque ouverture et par `reload`. */
function useLaunchSettings() {
  const run = useAdmin()
  const [s, setS] = useState<LaunchSettings | null>(null)
  const reload = useCallback(() => { run(api.getSettings).then(setS).catch(() => {}) }, [run])
  useEffect(reload, [reload])
  return [s, reload] as const
}

/** Ligne d'une limite : rouge ou orange en message, sinon en petit texte. */
function QuotaNote({ line }: { line: QuotaLine }) {
  const text = fill(line.text, line.vars)
  return line.tone === 'muted' ? <span className="small muted">{text}</span> : <Msg kind={line.tone === 'danger' ? 'err' : 'info'}>{text}</Msg>
}

export default function ProtoCut() {
  const [params] = useSearchParams()
  const { me } = useSession()
  const [settings] = useLaunchSettings()
  // Onglet choisi par la règle du menu de Clip (home-nav.ts) : `access` ne sert qu'aux sources de « Nouveau ».
  const tab = clipTabOf(params.get('onglet'), clipRights({ appsClip: true, admin: me?.is_superadmin }))
  const rights = clipRights({ appsClip: true, admin: me?.is_superadmin, access: settings?.access })
  return (
    <div className="pc">
      <div className="page-head">
        <div className="adm-head-text"><h1>Clip Maker</h1><p>Une vidéo longue → des clips verticaux sous-titrés : Whisper transcrit, Claude choisit les meilleurs moments, rendu 9:16.</p></div>
      </div>
      {tab === 'nouveau' && <NewTab settings={settings} rights={rights} />}
      {tab === 'projets' && <JobsTab />}
      {tab === 'reglages' && <SettingsTab />}
    </div>
  )
}

// --------------------------------------------------------------------------- Nouveau

const FILTERS_KEY = 'pc.filters'
const stored = (key: string) => { try { return localStorage.getItem(key) } catch { return null } }
const loadFilters = () => parseFilters(stored(FILTERS_KEY))

type Pick = { kind: 'url'; url: string; item?: SearchItem } | { kind: 'file'; file: File }

const CURRENT_KEY = 'pc.current'
const loadCurrent = () => parseCurrent(stored(CURRENT_KEY))

function NewTab({ settings, rights }: { settings: LaunchSettings | null; rights: ClipRights }) {
  const [pick, setPick] = useState<Pick | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const upload = (
    <>
      <button type="button" className="btn pc-upload-btn" onClick={() => fileInput.current?.click()}>
        <Icon name="upload" />Importer une vidéo
      </button>
      <input ref={fileInput} type="file" accept="video/*" hidden onChange={e => { const file = e.target.files?.[0]; if (file) setPick({ kind: 'file', file }); e.target.value = '' }} />
    </>
  )
  return (
    <div className="col" style={{ gap: 14 }}>
      {quotaLines(settings?.quota).map(l => <QuotaNote key={l.text} line={l} />)}
      {!settings && <Skeleton h={44} />}
      {settings && <Twitch settings={settings} admin={rights.admin} />}
      {settings && (canUseSource(rights, 'search')
        ? <Search onPick={setPick} upload={upload} />
        : <>{upload}<span className="small muted">Une vidéo de ton téléphone ou de ton ordinateur : Clip Maker en tire les meilleurs moments, en clips verticaux sous-titrés.</span></>)}
      {pick && <StartSheet pick={pick} onClose={() => setPick(null)} />}
    </div>
  )
}

/** Recherche, thèmes, tendances, filtres et lien collé (« recherche et liens »). */
function Search({ onPick, upload }: { onPick: (p: Pick) => void; upload: ReactNode }) {
  const run = useAdmin()
  const [q, setQ] = useState(() => { const c = loadCurrent(); return 'q' in c ? c.q : '' })
  const [f, setF] = useState(loadFilters)
  // Dernière liste ouverte (thème ou recherche) : on la retrouve en revenant d'un projet.
  const [current, setCurrent] = useState<Current>(loadCurrent)
  useEffect(() => { try { localStorage.setItem(CURRENT_KEY, JSON.stringify(current)) } catch { /* privé */ } }, [current])
  // Vidéos qui ont déjà un projet : signalées dans les résultats (le projet supprimé, la marque disparaît).
  const [projects, setProjects] = useState<Map<string, JobSummary>>(new Map())
  useEffect(() => {
    run(api.listJobs).then(r => setProjects(new Map(r.items.filter(j => j.url || j.video_id).map(j => [videoKey(j.url, j.video_id), j])))).catch(() => {})
  }, [run])
  const [items, setItems] = useState<SearchItem[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { try { localStorage.setItem(FILTERS_KEY, JSON.stringify(f)) } catch { /* privé */ } }, [f])

  // Résultats du thème ou de la recherche en cours, relus quand un filtre change.
  const searchChanged = useChangedOrMount(current, f, run)
  if (searchChanged) { setLoading(true); setErr(''); setItems(null) }
  useEffect(() => {
    let off = false
    const plan = searchPlan(current, f)
    const fetch = plan.kind === 'search' ? () => api.search(plan.query) : () => api.trending(plan.region, plan.category, plan.longOnly)
    run(fetch).then(r => { if (!off) setItems(r.items) }).catch(e => { if (!off) setErr(errorText(e)) }).finally(() => { if (!off) setLoading(false) })
    return () => { off = true }
  }, [current, f, run])

  const go = (e?: React.FormEvent) => {
    e?.preventDefault()
    const text = q.trim()
    if (!text) return
    if (looksLikeUrl(text)) { onPick({ kind: 'url', url: text }); return }
    setCurrent({ q: text })
  }
  const setFilter = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF(prev => ({ ...prev, [k]: v }))
  const theme = 'theme' in current ? current.theme : null
  const isTrend = theme === 'trend'
  const themeLabel = 'q' in current ? `« ${current.q} »` : THEMES.find(x => x.id === current.theme)?.label

  return (
    <>
      <form className="pc-search" onSubmit={go} role="search">
        <Icon name="search" />
        <input className="input" type="search" enterKeyHint="search" placeholder="Sujet (« podcast business ») ou lien d'une vidéo"
               aria-label="Recherche ou lien" value={q} onChange={e => setQ(e.target.value)} />
        <button className="btn btn-primary" type="submit" disabled={loading || !q.trim()}>{looksLikeUrl(q) ? 'Ouvrir' : 'Chercher'}</button>
      </form>
      <div className="pc-themes" role="group" aria-label="Thèmes">
        {THEMES.map(th => (
          <button key={th.id} type="button" className="chip" aria-pressed={theme === th.id}
                  onClick={() => { setQ(''); setCurrent({ theme: th.id }) }}>{th.label}</button>
        ))}
      </div>
      <div className="pc-filters" role="group" aria-label="Filtres">
        {isTrend
          ? <select className="chip" aria-label="Pays" value={f.region} onChange={e => setFilter('region', e.target.value as Region)}>
              {(Object.keys(REGION_LABEL) as Region[]).map(r => <option key={r} value={r}>{REGION_LABEL[r]}</option>)}
            </select>
          : <>
              {theme && (
                <select className="chip" aria-label="Langue" value={f.lang} onChange={e => setFilter('lang', e.target.value as Lang)}>
                  <option value="fr">Français</option><option value="world">Monde (anglais)</option>
                </select>
              )}
              <button type="button" className="chip" aria-pressed={f.cc} onClick={() => setFilter('cc', !f.cc)}>
                {f.cc && <Icon name="check" size={15} />}Creative Commons
              </button>
            </>}
        {!isTrend && 'q' in current && (
          <select className="chip" aria-label="Tri" value={f.sort} onChange={e => setFilter('sort', e.target.value as SearchQuery['sort'])}>
            <option value="views">Plus vues</option><option value="relevance">Pertinence</option><option value="date">Plus récentes</option>
          </select>
        )}
        <select className="chip" aria-label="Durée" value={f.duration} onChange={e => setFilter('duration', e.target.value as SearchQuery['duration'])}>
          <option value="any">{isTrend ? 'Plus de 4 min' : 'Toutes durées'}</option><option value="medium">4 à 20 min</option><option value="long">Plus de 20 min</option><option value="short">Moins de 4 min</option>
        </select>
        {!isTrend && (
          <select className="chip" aria-label="Date de mise en ligne" value={f.upload} onChange={e => setFilter('upload', e.target.value as SearchQuery['upload'])}>
            <option value="any">{theme ? 'Cette semaine' : 'Toutes dates'}</option><option value="today">Aujourd'hui</option>
            <option value="week">Cette semaine</option><option value="month">Ce mois-ci</option><option value="year">Cette année</option>
          </select>
        )}
      </div>
      {upload}
      <span className="small muted">{themeLabel}{isTrend ? ` · vidéos populaires du moment (${REGION_LABEL[f.region]}), toutes licences : vérifiez-la avant de publier` : ' · les plus vues'}</span>
      {err && <Msg kind="err">{err}</Msg>}
      {loading && <div className="pc-results"><Skeleton h={92} n={5} /></div>}
      {!loading && items && (items.length
        ? <ul className="pc-results" aria-label="Résultats">
            {items.map(it => {
              const job = projects.get(videoKey(it.url, it.id))
              return (
              <li key={it.id} className="pc-result-li">
                <button type="button" className="pc-result" onClick={() => onPick({ kind: 'url', url: it.url, item: it })}>
                  <span className="pc-result-img"><img src={it.thumbnail} alt="" loading="lazy" />{it.duration != null && <span className="pc-dur">{fmtTime(it.duration)}</span>}</span>
                  <span className="col" style={{ gap: 4, minWidth: 0, textAlign: 'left' }}>
                    <span className="strong pc-clamp2">{it.title}</span>
                    <span className="small muted ellipsis">{it.channel}</span>
                    <span className="small"><b>{fmtCount(it.views)}</b> <span className="muted">vues{it.published_at ? ` · ${ago(it.published_at)}` : ''}</span>
                      {it.license && isTrend && <span className="pc-cc">CC</span>}</span>
                  </span>
                </button>
                <span className="pc-result-links">
                  <a className="pc-origin tiny" href={it.url} target="_blank" rel="noreferrer">{originLabel(it.url)}<Icon name="external" size={13} /></a>
                  {job && (
                    <Link className="pc-has-job tiny" to={`${CLIP_ROOT}/${job.id}`}>
                      <Icon name="layers" size={13} />Déjà un projet · {STATUS_PILL[job.status]?.label ?? job.status}{job.done ? ` · ${job.done} clip${job.done > 1 ? 's' : ''}` : ''} · ouvrir
                    </Link>
                  )}
                </span>
              </li>
              )
            })}
          </ul>
        : <Msg>Aucun résultat{!isTrend && f.cc ? ' en Creative Commons : retirez ce filtre ou élargissez la date.' : '.'}</Msg>)}
    </>
  )
}

function StartSheet({ pick, onClose }: { pick: Pick; onClose: () => void }) {
  const run = useAdmin()
  const nav = useNavigate()
  const [settings, reloadSettings] = useLaunchSettings()
  const [source, setSource] = useState<Source | null>(pick.kind === 'file'
    ? { kind: 'upload', title: pick.file.name.replace(/\.[^.]+$/, ''), file_name: pick.file.name, license: 'Fichier importé' } : null)
  const [opts, setOpts] = useState<Options | null>(null)
  const [err, setErr] = useState('')
  const [sending, setSending] = useState<number | null>(null)
  const [waiting, setWaiting] = useState(false)
  const [costIds, setCostIds] = useState<string[]>([])
  const [ownFile, setOwnFile] = useState<File | null>(null)   // lien YouTube + vidéo déjà téléchargée ailleurs
  const ownInput = useRef<HTMLInputElement>(null)
  const abort = useRef<AbortController | null>(null)
  const file = pick.kind === 'file' ? pick.file : ownFile

  if (settings && !opts) setOpts(optionsOf(settings))
  useEffect(() => {
    if (pick.kind !== 'url') return
    let off = false
    run(() => api.probe(pick.url)).then(s => { if (!off) setSource(s) }).catch(e => { if (!off) setErr(errorText(e)) })
    return () => { off = true }
  }, [pick, run])
  useEffect(() => () => abort.current?.abort(), [])

  const tooLong = sourceTooLong(source, settings)
  const blocked = quotaLines(settings?.quota).filter(l => l.tone !== 'muted')
  const admin = settings && isAdminSettings(settings) ? settings : null
  const hasKey = claudeReady(settings)
  const auto = useAutoSchedule(!!opts && launchMode(opts, hasKey) === 'ai')
  const start = async () => {
    if (!opts || auto.problems.length) return
    setErr('')
    const sent = launchOptions(opts, { hasKey, auto: auto.payload() })
    try {
      let uploadId: string | undefined
      if (file) {
        abort.current = new AbortController()
        setSending(0)
        uploadId = await run(() => api.upload(file, (d, t) => setSending(d / t), abort.current?.signal, setWaiting))
      } else setSending(1)
      const job = pick.kind === 'file'
        ? await run(() => api.createJob({ ...sent, upload_id: uploadId }))
        : await run(() => api.createJob({ ...sent, url: source?.url || pick.url, source: source || undefined, cost_ids: costIds, upload_id: uploadId }))
      nav(`${CLIP_ROOT}/${job.id}`)
    } catch (e) {
      setErr(errorText(e)); setSending(null)
      if (e instanceof ApiError && clipErrorCode(e.data) === CLIP_ERROR.quota) reloadSettings()
    }
  }
  const item = pick.kind === 'url' ? pick.item : undefined
  const originUrl = pick.kind === 'url' ? source?.url || pick.url : null
  const origin = originUrl && <a className="small" href={originUrl} target="_blank" rel="noreferrer">{originLabel(originUrl)} <Icon name="external" size={13} /></a>
  return (
    <Sheet title="Nouveau projet" onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 16 }}>
        {source ? <SourceCard source={source}>{origin}</SourceCard>
          : item ? <SourceCard source={{ kind: 'url', title: item.title, channel: item.channel, duration: item.duration, views: item.views, thumbnail: item.thumbnail, license: item.license }}>{origin}</SourceCard>
          : !err && <Skeleton h={90} />}
        {pick.kind === 'url' && !source && !err && <span className="small muted">Lecture de la fiche (vues, licence, moments les plus revus)…</span>}
        {source && <Heatmap source={source} />}
        {source && pick.kind === 'url' && !source.heatmap?.length && <span className="tiny muted">Pas de courbe d'audience pour cette vidéo (trop peu vue, ou hors YouTube) : Claude s'appuiera sur le texte seul.</span>}
        {err && <Msg kind="err">{err}</Msg>}
        {tooLong && <QuotaNote line={tooLong} />}
        {!err && blocked.map(l => <QuotaNote key={l.text} line={l} />)}
        {admin && !admin.has_key && <Msg>Sans clé Anthropic (rubrique {sending == null ? <Link to={`${CLIP_ROOT}?onglet=reglages`}>Réglages</Link> : 'Réglages'}), les clips sont choisis aux pics d'audience, sans IA.</Msg>}
        {opts && <OptionsForm value={opts} onChange={setOpts} hasKey={hasKey} auto={auto} duration={source?.duration}
                              source={pick.kind === 'url' ? source : null} onCost={c => setCostIds(ids => [...ids, c.id])} />}
        {opts && admin?.has_key && (
          <label className="field">Modèle pour la sélection des moments
            <select className="select" value={opts.model || admin.model} onChange={e => setOpts({ ...opts, model: e.target.value })}>
              {admin.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
            </select>
          </label>
        )}
        {pick.kind === 'url' && source && (
          <div className="col" style={{ gap: 6 }}>
            {ownFile
              ? <span className="row" style={{ gap: 8 }}><Pill tone="info" dot>Fichier : {ownFile.name} ({fmtSize(ownFile.size)})</Pill>
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOwnFile(null)} disabled={sending != null}>Retirer</button></span>
              : <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => ownInput.current?.click()}>
                  <Icon name="upload" size={16} />J’ai déjà le fichier de cette vidéo
                </button>}
            <span className="tiny muted">{ownFile ? 'Ton fichier sert de vidéo ; la fiche YouTube (vues, courbe d’audience) est gardée.' : 'Téléchargée ailleurs ? Envoie-la : pas de téléchargement par le serveur, la fiche YouTube est gardée.'}</span>
            <input ref={ownInput} type="file" accept="video/*" hidden onChange={e => { const f = e.target.files?.[0]; if (f) setOwnFile(f); e.target.value = '' }} />
          </div>
        )}
        {sending != null && file && (
          <div className="col" style={{ gap: 6 }}>
            <Progress value={Math.round(sending * 100)} max={100} label="Import du fichier" />
            <span className="tiny muted">{waiting ? 'Serveur momentanément injoignable (mise à jour ?) : l’import reprend tout seul dès son retour.' : `Import : ${Math.round(sending * 100)} % de ${fmtSize(file.size)}. Gardez la page ouverte.`}</span>
          </div>
        )}
        <div className="pc-sheet-actions">
          <button type="button" className="btn btn-primary btn-block btn-lg" onClick={start}
                  disabled={!opts || sending != null || !!tooLong || !canLaunch(settings?.quota) || auto.problems.length > 0 || (pick.kind === 'url' && !source)}>
            <Icon name="bolt" />{sending != null ? 'Envoi…' : 'Lancer le découpage'}
          </button>
        </div>
      </div>
    </Sheet>
  )
}

// --------------------------------------------------------------------------- Projets

function JobsTab() {
  const run = useAdmin()
  const [jobs, setJobs] = useState<JobSummary[] | null>(null)
  const [err, setErr] = useState('')
  const load = () => run(api.listJobs).then(r => setJobs(r.items)).catch(e => setErr(errorText(e)))
  useEffect(() => { load() }, [run]) // eslint-disable-line react-hooks/exhaustive-deps -- load, recréée à chaque rendu, ne lit que run, déjà dans le tableau
  usePoll(load, listPollActive(jobs), 3000)
  if (err) return <Msg kind="err">{err}</Msg>
  if (!jobs) return <Skeleton h={88} n={4} />
  if (!jobs.length) return <Msg>Aucun projet pour l'instant : lancez-en un depuis la rubrique <Link to={CLIP_ROOT}>Nouveau</Link>.</Msg>
  return (
    <ul className="pc-jobs">
      {jobs.map(j => {
        const { label, tone } = STATUS_PILL[j.status] ?? { label: j.status, tone: 'muted' }
        const step = STEPS.find(([k]) => k === j.step)?.[1]
        return (
          <li key={j.id}>
            <Link to={`${CLIP_ROOT}/${j.id}`} className="pc-job">
              <span className="pc-job-img">{(j.has_thumb || j.thumbnail) ? <img src={j.has_thumb ? api.thumbUrl(j.id) : j.thumbnail ?? undefined} alt="" loading="lazy" /> : <Icon name="video" />}</span>
              <span className="col" style={{ gap: 6, minWidth: 0, flex: 1 }}>
                <span className="strong pc-clamp2">{j.title || 'Sans titre'}</span>
                <span className="row" style={{ gap: 6 }}>
                  <Pill tone={tone} dot>{label}</Pill>
                  {busy(j.status) && step && <span className="tiny muted">{step}</span>}
                  {j.clips > 0 && <span className="tiny muted">{j.done}/{j.clips} clips</span>}
                  {publicationParts(j.publications).map(p => (
                    <span key={p.text} className={`tiny ${p.tone === 'danger' ? 'status-danger' : 'muted'}`}>· {fill(p.text, p.vars)}</span>
                  ))}
                  {j.duration != null && <span className="tiny muted">{fmtTime(j.duration)}</span>}
                </span>
                {busy(j.status) && <Progress value={Math.round(j.progress * 100)} max={100} label="Avancement" />}
              </span>
              <Icon name="right" />
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
