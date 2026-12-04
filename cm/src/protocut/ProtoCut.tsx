// Proto Cut (/admin/proto-cut, superadmins) : une vidéo longue → des clips verticaux sous-titrés.
// Onglets : « Nouveau » (recherche YouTube triée par vues, Creative Commons par défaut, lien collé ou fichier importé),
// « Projets » (en cours et finis), « Réglages » (clé Anthropic, Whisper, cookies YouTube…). La page d'un projet est
// ProtoCutJob.tsx. Prototype pour des démos : textes en français seulement.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Icon, Msg, Seg, Sheet, Skeleton } from '../components/ui'
import { AdminHead, Pill, Progress, errorText, useAdmin } from '../pages/admin/shared'
import * as api from './api'
import type { Costs, JobSummary, Options, SearchItem, SearchQuery, Settings, Source, Status } from './api'
import { MODEL_LABEL, STEPS, THEMES, ago, fmtUsd, modelOption, themeQuery, type Lang, busy, fmtCount, fmtSize, fmtTime, looksLikeUrl, originLabel } from './logic'
import { CostCard, Heatmap, OptionsForm, PlacementFrame, SourceCard, usePoll } from './parts'
import './protocut.css'
import '../pages/settings/notifications.css'   // interrupteur .nt-switch

type Tab = 'nouveau' | 'projets' | 'reglages'

export default function ProtoCut() {
  const [params, setParams] = useSearchParams()
  const tab = (params.get('onglet') as Tab) || 'nouveau'
  const setTab = (t: Tab) => setParams(t === 'nouveau' ? {} : { onglet: t }, { replace: true })
  return (
    <div className="pc">
      <AdminHead title="Proto Cut">Une vidéo longue → des clips verticaux sous-titrés : recherche, Whisper, Claude choisit les meilleurs moments, rendu 9:16.</AdminHead>
      <Seg<Tab> label="Rubriques de Proto Cut" value={tab} onChange={setTab}
                options={[['nouveau', 'Nouveau'], ['projets', 'Projets'], ['reglages', 'Réglages']]} />
      {tab === 'nouveau' && <NewTab />}
      {tab === 'projets' && <JobsTab />}
      {tab === 'reglages' && <SettingsTab />}
    </div>
  )
}

// --------------------------------------------------------------------------- Nouveau

const FILTERS_KEY = 'pc.filters'
type Filters = Omit<SearchQuery, 'q'> & { lang: Lang; region: 'FR' | 'US' | 'GB' }
const DEFAULT_FILTERS: Filters = { sort: 'views', cc: true, duration: 'any', upload: 'any', lang: 'fr', region: 'FR' }
function loadFilters(): Filters {
  try { return { ...DEFAULT_FILTERS, ...JSON.parse(localStorage.getItem(FILTERS_KEY) || '{}') } }
  catch { return DEFAULT_FILTERS }
}

type Pick = { kind: 'url'; url: string; item?: SearchItem } | { kind: 'file'; file: File }

type Current = { kind: 'theme'; id: string } | { kind: 'search'; q: string }
const CURRENT_KEY = 'pc.current'
function loadCurrent(): Current {
  try { const c = JSON.parse(localStorage.getItem(CURRENT_KEY) || 'null'); if (c && (c.kind === 'theme' || (c.kind === 'search' && c.q))) return c } catch { /* privé */ }
  return { kind: 'theme', id: 'trend' }
}
/** Identifiant d'une vidéo YouTube dans un lien (watch, youtu.be, shorts), pour relier un résultat à son projet. */
const videoKey = (url?: string | null, id?: string | null) => id || (url || '').match(/(?:v=|youtu\.be\/|shorts\/)([\w-]{6,})/)?.[1] || url || ''

function NewTab() {
  const run = useAdmin()
  const [q, setQ] = useState(() => { const c = loadCurrent(); return c.kind === 'search' ? c.q : '' })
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
  const [pick, setPick] = useState<Pick | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  useEffect(() => { try { localStorage.setItem(FILTERS_KEY, JSON.stringify(f)) } catch { /* privé */ } }, [f])

  // Résultats du thème ou de la recherche en cours, relus quand un filtre change.
  useEffect(() => {
    let off = false
    setLoading(true); setErr(''); setItems(null)
    const { lang: _l, region, ...sf } = f
    const tq = current.kind === 'theme' ? themeQuery(current.id, f.lang) : null
    // Thèmes : « du moment » = cette semaine si aucune date n'est choisie.
    const fetch = current.kind === 'search' ? () => api.search({ q: current.q, ...sf })
      : tq ? () => api.search({ q: tq, ...sf, sort: 'views', upload: f.upload === 'any' ? 'week' : f.upload })
      : () => api.trending(region, '0', f.duration !== 'short')
    run(fetch).then(r => { if (!off) setItems(r.items) }).catch(e => { if (!off) setErr(errorText(e)) }).finally(() => { if (!off) setLoading(false) })
    return () => { off = true }
  }, [current, f, run])

  const go = (e?: React.FormEvent) => {
    e?.preventDefault()
    const text = q.trim()
    if (!text) return
    if (looksLikeUrl(text)) { setPick({ kind: 'url', url: text }); return }
    setCurrent({ kind: 'search', q: text })
  }
  const setFilter = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF(prev => ({ ...prev, [k]: v }))
  const isTrend = current.kind === 'theme' && current.id === 'trend'
  const themeLabel = current.kind === 'theme' ? THEMES.find(x => x.id === current.id)?.label : `« ${current.q} »`

  return (
    <div className="col" style={{ gap: 14 }}>
      <form className="pc-search" onSubmit={go} role="search">
        <Icon name="search" />
        <input className="input" type="search" enterKeyHint="search" placeholder="Sujet (« podcast business ») ou lien d'une vidéo"
               aria-label="Recherche ou lien" value={q} onChange={e => setQ(e.target.value)} />
        <button className="btn btn-primary" type="submit" disabled={loading || !q.trim()}>{looksLikeUrl(q) ? 'Ouvrir' : 'Chercher'}</button>
      </form>
      <div className="pc-themes" role="group" aria-label="Thèmes">
        {THEMES.map(th => (
          <button key={th.id} type="button" className="chip" aria-pressed={current.kind === 'theme' && current.id === th.id}
                  onClick={() => { setQ(''); setCurrent({ kind: 'theme', id: th.id }) }}>{th.label}</button>
        ))}
      </div>
      <div className="pc-filters" role="group" aria-label="Filtres">
        {isTrend
          ? <select className="chip" aria-label="Pays" value={f.region} onChange={e => setFilter('region', e.target.value as Filters['region'])}>
              <option value="FR">France</option><option value="US">États-Unis</option><option value="GB">Royaume-Uni</option>
            </select>
          : <>
              {current.kind === 'theme' && (
                <select className="chip" aria-label="Langue" value={f.lang} onChange={e => setFilter('lang', e.target.value as Lang)}>
                  <option value="fr">Français</option><option value="world">Monde (anglais)</option>
                </select>
              )}
              <button type="button" className="chip" aria-pressed={f.cc} onClick={() => setFilter('cc', !f.cc)}>
                {f.cc && <Icon name="check" size={15} />}Creative Commons
              </button>
            </>}
        {!isTrend && current.kind === 'search' && (
          <select className="chip" aria-label="Tri" value={f.sort} onChange={e => setFilter('sort', e.target.value as SearchQuery['sort'])}>
            <option value="views">Plus vues</option><option value="relevance">Pertinence</option><option value="date">Plus récentes</option>
          </select>
        )}
        <select className="chip" aria-label="Durée" value={f.duration} onChange={e => setFilter('duration', e.target.value as SearchQuery['duration'])}>
          <option value="any">{isTrend ? 'Plus de 4 min' : 'Toutes durées'}</option><option value="medium">4 à 20 min</option><option value="long">Plus de 20 min</option><option value="short">Moins de 4 min</option>
        </select>
        {!isTrend && (
          <select className="chip" aria-label="Date de mise en ligne" value={f.upload} onChange={e => setFilter('upload', e.target.value as SearchQuery['upload'])}>
            <option value="any">{current.kind === 'theme' ? 'Cette semaine' : 'Toutes dates'}</option><option value="today">Aujourd'hui</option>
            <option value="week">Cette semaine</option><option value="month">Ce mois-ci</option><option value="year">Cette année</option>
          </select>
        )}
      </div>
      <button type="button" className="btn pc-upload-btn" onClick={() => fileInput.current?.click()}>
        <Icon name="upload" />Importer une vidéo du téléphone
      </button>
      <input ref={fileInput} type="file" accept="video/*" hidden onChange={e => { const file = e.target.files?.[0]; if (file) setPick({ kind: 'file', file }); e.target.value = '' }} />
      <span className="small muted">{themeLabel}{isTrend ? ` · vidéos populaires du moment (${({ FR: 'France', US: 'États-Unis', GB: 'Royaume-Uni' })[f.region]}), toutes licences : vérifiez-la avant de publier` : ' · les plus vues'}</span>
      {err && <Msg kind="err">{err}</Msg>}
      {loading && <div className="pc-results"><Skeleton h={92} n={5} /></div>}
      {!loading && items && (items.length
        ? <ul className="pc-results" aria-label="Résultats">
            {items.map(it => {
              const job = projects.get(videoKey(it.url, it.id))
              return (
              <li key={it.id} className="pc-result-li">
                <button type="button" className="pc-result" onClick={() => setPick({ kind: 'url', url: it.url, item: it })}>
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
                    <Link className="pc-has-job tiny" to={`/admin/proto-cut/${job.id}`}>
                      <Icon name="layers" size={13} />Déjà un projet · {(STATUS_PILL[job.status] || [job.status])[0]}{job.done ? ` · ${job.done} clip${job.done > 1 ? 's' : ''}` : ''} · ouvrir
                    </Link>
                  )}
                </span>
              </li>
              )
            })}
          </ul>
        : <Msg>Aucun résultat{!isTrend && f.cc ? ' en Creative Commons : retirez ce filtre ou élargissez la date.' : '.'}</Msg>)}
      {pick && <StartSheet pick={pick} onClose={() => setPick(null)} />}
    </div>
  )
}

function useSettings() {
  const run = useAdmin()
  const [s, setS] = useState<Settings | null>(null)
  useEffect(() => { run(api.getSettings).then(setS).catch(() => {}) }, [run])
  return [s, setS] as const
}

const optionsOf = (s: Settings): Options => ({ montage: s.montage_auto ? 'ai' : 'simple', review: s.review, clips: s.clips, min_sec: s.min_sec, max_sec: s.max_sec, style: s.style, layout: s.layout, instructions: s.instructions, model: s.model })

function StartSheet({ pick, onClose }: { pick: Pick; onClose: () => void }) {
  const run = useAdmin()
  const nav = useNavigate()
  const [settings] = useSettings()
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

  useEffect(() => { if (settings && !opts) setOpts(optionsOf(settings)) }, [settings, opts])
  useEffect(() => {
    if (pick.kind !== 'url') return
    let off = false
    run(() => api.probe(pick.url)).then(s => { if (!off) setSource(s) }).catch(e => { if (!off) setErr(errorText(e)) })
    return () => { off = true }
  }, [pick, run])
  useEffect(() => () => abort.current?.abort(), [])

  const tooLong = !!(settings && source?.duration && source.duration > settings.max_source_min * 60)
  const start = async () => {
    if (!opts) return
    setErr('')
    try {
      let job
      let uploadId: string | undefined
      if (file) {
        abort.current = new AbortController()
        setSending(0)
        uploadId = await run(() => api.upload(file, (d, t) => setSending(d / t), abort.current!.signal, setWaiting))
      } else setSending(1)
      job = pick.kind === 'file'
        ? await run(() => api.createJob({ ...opts, upload_id: uploadId }))
        : await run(() => api.createJob({ ...opts, url: source?.url || pick.url, source: source || undefined, cost_ids: costIds, upload_id: uploadId }))
      nav(`/admin/proto-cut/${job.id}`)
    } catch (e) { setErr(errorText(e)); setSending(null) }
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
        {tooLong && <Msg kind="err">Vidéo plus longue que la limite ({settings!.max_source_min} min, onglet Réglages).</Msg>}
        {settings && !settings.has_key && <Msg>Sans clé Anthropic (onglet Réglages), les clips sont choisis aux pics d'audience, sans IA.</Msg>}
        {opts && <OptionsForm value={opts} onChange={setOpts} withInstructions={!!settings?.has_key} duration={source?.duration}
                              source={pick.kind === 'url' ? source : null} onCost={c => setCostIds(ids => [...ids, c.id])} />}
        {opts && settings?.has_key && (
          <label className="field">Modèle pour la sélection des moments
            <select className="select" value={opts.model || settings.model} onChange={e => setOpts({ ...opts, model: e.target.value })}>
              {settings.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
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
                  disabled={!opts || sending != null || tooLong || (pick.kind === 'url' && !source)}>
            <Icon name="bolt" />{sending != null ? 'Envoi…' : 'Lancer le découpage'}
          </button>
        </div>
      </div>
    </Sheet>
  )
}

// --------------------------------------------------------------------------- Projets

export const STATUS_PILL: Record<string, [string, 'ok' | 'warn' | 'danger' | 'info' | 'muted']> = {
  queued: ['En attente', 'muted'], running: ['En cours', 'info'], done: ['Terminé', 'ok'], error: ['Erreur', 'danger'], interrupted: ['Reprise…', 'warn'], review: ['À valider', 'info'],
}

function JobsTab() {
  const run = useAdmin()
  const [jobs, setJobs] = useState<JobSummary[] | null>(null)
  const [err, setErr] = useState('')
  const load = () => run(api.listJobs).then(r => setJobs(r.items)).catch(e => setErr(errorText(e)))
  useEffect(() => { load() }, [run]) // eslint-disable-line react-hooks/exhaustive-deps
  usePoll(load, !!jobs?.some(j => busy(j.status)), 3000)
  if (err) return <Msg kind="err">{err}</Msg>
  if (!jobs) return <Skeleton h={88} n={4} />
  if (!jobs.length) return <Msg>Aucun projet pour l'instant : lancez-en un depuis l'onglet « Nouveau ».</Msg>
  return (
    <ul className="pc-jobs">
      {jobs.map(j => {
        const [label, tone] = STATUS_PILL[j.status] || [j.status, 'muted']
        const step = STEPS.find(([k]) => k === j.step)?.[1]
        return (
          <li key={j.id}>
            <Link to={`/admin/proto-cut/${j.id}`} className="pc-job">
              <span className="pc-job-img">{(j.has_thumb || j.thumbnail) ? <img src={j.has_thumb ? api.thumbUrl(j.id) : j.thumbnail!} alt="" loading="lazy" /> : <Icon name="video" />}</span>
              <span className="col" style={{ gap: 6, minWidth: 0, flex: 1 }}>
                <span className="strong pc-clamp2">{j.title || 'Sans titre'}</span>
                <span className="row" style={{ gap: 6 }}>
                  <Pill tone={tone} dot>{label}</Pill>
                  {busy(j.status) && step && <span className="tiny muted">{step}</span>}
                  {j.clips > 0 && <span className="tiny muted">{j.done}/{j.clips} clips</span>}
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

// --------------------------------------------------------------------------- Réglages

const TOOL_LABEL: Record<string, string> = { ffmpeg: 'ffmpeg', yt_dlp: 'yt-dlp', deno: 'Deno (YouTube)', whisper: 'Whisper', opencv: 'OpenCV (visages)', anthropic: 'SDK Anthropic' }
const WHISPER_LABEL: Record<string, string> = { base: 'base (rapide)', small: 'small', medium: 'medium (lent)', 'large-v3-turbo': 'large-v3-turbo (très lent)' }

function SettingsTab() {
  const run = useAdmin()
  const [s, setS] = useSettings()
  const [status, setStatus] = useState<Status | null>(null)
  const [key, setKey] = useState('')
  const [cookies, setCookies] = useState('')
  const [proxy, setProxy] = useState('')
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err' | 'info'; text: string } | null>(null)
  const [busyKey, setBusyKey] = useState(false)
  useEffect(() => { run(api.getStatus).then(setStatus).catch(() => {}) }, [run])

  const save = async (patch: Parameters<typeof api.saveSettings>[0], ok = 'Enregistré.') => {
    setMsg(null)
    try { setS(await run(() => api.saveSettings(patch))); setMsg({ kind: 'ok', text: ok }); return true }
    catch (e) { setMsg({ kind: 'err', text: errorText(e) }); return false }
  }
  const test = async () => {
    setBusyKey(true); setMsg(null)
    try {
      const r = await run(api.testKey)
      setMsg(r.ok ? { kind: 'ok', text: `Clé valide : ${r.name || r.model} répond.` } : { kind: 'err', text: r.error || 'Clé refusée.' })
    } catch (e) { setMsg({ kind: 'err', text: errorText(e) }) } finally { setBusyKey(false) }
  }
  const readCookies = async (file?: File) => { if (file) setCookies(await file.text()) }
  if (!s) return <Skeleton h={300} />
  return (
    <div className="col" style={{ gap: 14 }}>
      {msg && <Msg kind={msg.kind}>{msg.text}</Msg>}
      <section className="card col" aria-labelledby="pc-key">
        <h2 id="pc-key" className="pc-h2">Clé Anthropic</h2>
        <p className="small muted">Claude lit la transcription et choisit les meilleurs moments. La clé est chiffrée sur le serveur et ne ressort jamais.</p>
        {s.has_key && <span className="row" style={{ gap: 8 }}><Pill tone="ok" dot>Clé enregistrée</Pill><code className="small">{s.key_hint}</code></span>}
        <div className="row" style={{ gap: 8 }}>
          <input className="input" type="password" autoComplete="off" placeholder={s.has_key ? 'Remplacer la clé (sk-ant-…)' : 'sk-ant-…'}
                 aria-label="Clé Anthropic" value={key} onChange={e => setKey(e.target.value)} style={{ flex: '1 1 220px' }} />
          <button className="btn btn-primary" type="button" disabled={!key.trim()} onClick={async () => { if (await save({ anthropic_key: key.trim() }, 'Clé enregistrée.')) setKey('') }}>Enregistrer</button>
        </div>
        {s.has_key && (
          <div className="row" style={{ gap: 8 }}>
            <button className="btn btn-sm" type="button" onClick={test} disabled={busyKey}>{busyKey ? 'Test…' : 'Tester la clé'}</button>
            <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={() => save({ anthropic_key: '' }, 'Clé retirée.')}>Retirer</button>
          </div>
        )}
        <label className="field">Modèle : sélection des meilleurs moments <span className="field-hint">Lit toute la transcription : la qualité compte, Opus par défaut.</span>
          <select className="select" value={s.model} onChange={e => save({ model: e.target.value })}>
            {s.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
          </select>
        </label>
        <label className="field">Modèle : idées de consignes <span className="field-hint">Petite tâche (titre, description, miniature) : Haiku suffit et coûte ~40 fois moins.</span>
          <select className="select" value={s.model_suggest} onChange={e => save({ model_suggest: e.target.value })}>
            {s.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
          </select>
        </label>
        <label className="field">Modèle : montage par calques <span className="field-hint">Regarde 5 images de chaque moment et place les calques (tête, jeu, objet suivi) : Sonnet par défaut.</span>
          <select className="select" value={s.model_montage} onChange={e => save({ model_montage: e.target.value })}>
            {s.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
          </select>
        </label>
        <label className="row-nw" style={{ gap: 10 }}>
          <input type="checkbox" role="switch" className="nt-switch" checked={s.montage_auto} onChange={e => save({ montage_auto: e.target.checked })} />
          <span className="small"><b>Montage par l’IA pour chaque moment</b><br /><span className="muted">{s.montage_auto
            ? 'Les moments arrivent déjà montés en calques (modifiables dans l’éditeur). Un appel par moment.'
            : 'Cadrage simple par défaut ; le bouton « Proposer un montage » de l’éditeur reste là.'}</span></span>
        </label>
        <div className="field">Réflexion (sélection)
          <Seg label="Effort de Claude" value={s.effort} options={[['low', 'Rapide'], ['medium', 'Normale'], ['high', 'Poussée']]} onChange={effort => save({ effort })} />
        </div>
      </section>

      <section className="card col" aria-labelledby="pc-def">
        <h2 id="pc-def" className="pc-h2">Découpage par défaut</h2>
        <OptionsForm value={optionsOf(s)} withInstructions={false} onChange={o => save({ review: o.review, clips: o.clips, min_sec: o.min_sec, max_sec: o.max_sec, style: o.style, layout: o.layout })} />
      </section>

      <section className="card col" aria-labelledby="pc-place">
        <h2 id="pc-place" className="pc-h2">Emplacement des sous-titres</h2>
        <PlacementFrame value={{ sub_bottom: s.sub_bottom, sub_side: s.sub_side, hook_top: s.hook_top }} onChange={p => save(p)} />
      </section>

      <section className="card col" aria-labelledby="pc-whisper">
        <h2 id="pc-whisper" className="pc-h2">Transcription (Whisper)</h2>
        <label className="field">Modèle <span className="field-hint">Sur le processeur du serveur : « base » transcrit ~15 fois plus vite que le temps réel, « small » ~4 fois.</span>
          <select className="select" value={s.whisper_model} onChange={e => save({ whisper_model: e.target.value })}>
            {s.whisper_models.map(m => <option key={m} value={m}>{WHISPER_LABEL[m] || m}</option>)}
          </select>
        </label>
        <label className="field">Langue
          <select className="select" value={s.language} onChange={e => save({ language: e.target.value })}>
            <option value="auto">Détection automatique</option><option value="fr">Français</option><option value="en">Anglais</option>
            <option value="es">Espagnol</option><option value="de">Allemand</option><option value="it">Italien</option><option value="pt">Portugais</option>
          </select>
        </label>
        <label className="field">Durée maximale d'une vidéo (minutes)
          <input className="input" type="number" min={1} max={240} defaultValue={s.max_source_min}
                 onBlur={e => { const v = Number(e.target.value); if (v && v !== s.max_source_min) save({ max_source_min: v }) }} />
        </label>
      </section>

      <CostsSection />

      <PcRelay s={s} save={save} />

      <section className="card col" aria-labelledby="pc-yt">
        <h2 id="pc-yt" className="pc-h2">Accès à YouTube</h2>
        <p className="small muted">Depuis un serveur, YouTube demande souvent de « confirmer que vous n'êtes pas un robot ». Deux options : les cookies
          d'un compte YouTube dédié (fichier cookies.txt exporté du navigateur), ou un proxy. Sinon, importez la vidéo depuis le téléphone.</p>
        <div className="row" style={{ gap: 8 }}>
          {s.has_cookies ? <Pill tone="ok" dot>Cookies enregistrés</Pill> : <Pill tone="muted">Pas de cookies</Pill>}
          {s.has_proxy ? <Pill tone="ok" dot>Proxy enregistré</Pill> : <Pill tone="muted">Pas de proxy</Pill>}
        </div>
        <label className="field">Fichier cookies.txt
          <input className="input" type="file" accept=".txt,text/plain" onChange={e => readCookies(e.target.files?.[0])} />
        </label>
        {cookies && <span className="tiny muted">{cookies.split('\n').filter(l => l && !l.startsWith('#')).length} cookies lus.</span>}
        <div className="row" style={{ gap: 8 }}>
          <button className="btn btn-sm" type="button" disabled={!cookies} onClick={async () => { if (await save({ cookies }, 'Cookies enregistrés.')) setCookies('') }}>Enregistrer les cookies</button>
          {s.has_cookies && <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={() => save({ cookies: '' }, 'Cookies retirés.')}>Retirer</button>}
        </div>
        <label className="field">Proxy <span className="field-hint">http://utilisateur:motdepasse@hôte:port</span>
          <input className="input" type="password" autoComplete="off" value={proxy} onChange={e => setProxy(e.target.value)} placeholder={s.has_proxy ? 'Remplacer le proxy' : 'http://…'} />
        </label>
        <div className="row" style={{ gap: 8 }}>
          <button className="btn btn-sm" type="button" disabled={!proxy.trim()} onClick={async () => { if (await save({ proxy: proxy.trim() }, 'Proxy enregistré.')) setProxy('') }}>Enregistrer le proxy</button>
          {s.has_proxy && <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={() => save({ proxy: '' }, 'Proxy retiré.')}>Retirer</button>}
        </div>
      </section>

      {status && (
        <section className="card col" aria-labelledby="pc-tools">
          <h2 id="pc-tools" className="pc-h2">Serveur</h2>
          <div className="row" style={{ gap: 6 }}>
            {Object.entries(status.tools).map(([k, ok]) => <Pill key={k} tone={ok ? 'ok' : 'danger'} dot>{TOOL_LABEL[k] || k}</Pill>)}
          </div>
          {status.disk && <span className="small muted">Disque : {status.disk.free_gb} Go libres sur {status.disk.total_gb} Go.</span>}
          {!status.ready && <Msg kind="err">Outils manquants : reconstruisez l'image de l'API (requirements.txt).</Msg>}
        </section>
      )}
    </div>
  )
}

/** Relais par le PC de Nathan : YouTube refuse les serveurs, pas sa connexion (claude-cloud, scripts/relais_video.py). */
function PcRelay({ s, save }: { s: Settings; save: (p: Parameters<typeof api.saveSettings>[0], ok?: string) => Promise<boolean> }) {
  const run = useAdmin()
  const [url, setUrl] = useState(s.pc_url || '')
  const [token, setToken] = useState('')
  const [test, setTest] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const [busyTest, setBusyTest] = useState(false)
  const ready = !!s.pc_url && s.has_pc_token
  const check = async () => {
    setBusyTest(true); setTest(null)
    try {
      const r = await run(api.testPc)
      setTest(r.ok ? { kind: 'ok', text: `Le PC répond (yt-dlp ${r.yt_dlp}).${r.missing?.length ? ` Manque : ${r.missing.join(', ')}.` : ''}` }
        : { kind: 'err', text: r.error || `Manque sur le PC : ${(r.missing || []).join(', ')}.` })
    } catch (e) { setTest({ kind: 'err', text: errorText(e) }) } finally { setBusyTest(false) }
  }
  return (
    <section className="card col" aria-labelledby="pc-relay">
      <h2 id="pc-relay" className="pc-h2">Relais par mon PC</h2>
      <p className="small muted">YouTube refuse ce serveur mais pas la connexion de ton PC : quand il bloque, le PC (serveur de voix allumé)
        télécharge la vidéo, puis Proto Cut la récupère. Jeton : <code>python3 scripts/relais_video.py jeton</code> sur le PC.</p>
      <span className="row" style={{ gap: 8 }}>
        {ready ? <Pill tone="ok" dot>Relais configuré</Pill> : <Pill tone="muted">Relais non configuré</Pill>}
      </span>
      <label className="field">Adresse du PC
        <input className="input" type="url" inputMode="url" placeholder="https://msi.tail99f7c7.ts.net" value={url} onChange={e => setUrl(e.target.value)} />
      </label>
      <label className="field">Jeton du relais
        <input className="input" type="password" autoComplete="off" placeholder={s.has_pc_token ? 'Remplacer le jeton' : 'Jeton affiché par le PC'}
               value={token} onChange={e => setToken(e.target.value)} />
      </label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn btn-sm btn-primary" type="button" disabled={!url.trim() || (!token.trim() && !s.has_pc_token)}
                onClick={async () => { if (await save({ pc_url: url.trim(), ...(token.trim() ? { pc_token: token.trim() } : {}) }, 'Relais enregistré.')) setToken('') }}>Enregistrer</button>
        {ready && <button className="btn btn-sm" type="button" onClick={check} disabled={busyTest}>{busyTest ? 'Test…' : 'Tester le PC'}</button>}
        {ready && <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={() => save({ pc_url: '', pc_token: '', pc_always: false }, 'Relais retiré.')}>Retirer</button>}
      </div>
      {test && <Msg kind={test.kind}>{test.text}</Msg>}
      {ready && (
        <label className="row-nw" style={{ gap: 10 }}>
          <input type="checkbox" role="switch" className="nt-switch" checked={s.pc_always} onChange={e => save({ pc_always: e.target.checked })} />
          <span className="small">Toujours télécharger par le PC <span className="muted">(sinon : seulement quand YouTube refuse le serveur)</span></span>
        </label>
      )}
    </section>
  )
}

/** Dépenses de Claude : total, par modèle, par outil, 30 derniers jours, et les projets qui ont coûté. */
function CostsSection() {
  const run = useAdmin()
  const [c, setC] = useState<Costs | null>(null)
  useEffect(() => { run(api.getCosts).then(setC).catch(() => {}) }, [run])
  if (!c) return null
  const days = Object.entries(c.days).sort(([a], [b]) => a.localeCompare(b))
  const max = Math.max(0.000001, ...days.map(([, v]) => v))
  return (
    <section className="card col" aria-labelledby="pc-costs">
      <h2 id="pc-costs" className="pc-h2">Dépenses IA (API Anthropic)</h2>
      {!c.total.calls ? <span className="small muted">Aucun appel à Claude pour l’instant.</span> : (
        <>
          <CostCard costs={c.total} tools={c.tools} title="Total" />
          {days.length > 1 && (
            <div className="pc-days" aria-label="Dépenses des 30 derniers jours">
              {days.map(([d, v]) => <span key={d} title={`${d} : ${fmtUsd(v)}`} style={{ height: `${Math.max(4, (v / max) * 100)}%` }} />)}
            </div>
          )}
          {c.jobs.length > 0 && (
            <ul className="pc-cost-jobs">
              {c.jobs.map(j => (
                <li key={j.id}><Link to={`/admin/proto-cut/${j.id}`} className="ellipsis">{j.title || j.id}</Link>
                  <span className="tiny muted">{Object.keys(j.by_model).map(m => MODEL_LABEL[m] || m).join(', ')}</span><b className="small">{fmtUsd(j.usd)}</b></li>
              ))}
            </ul>
          )}
          <span className="tiny muted">Estimation aux prix publics de l’API (entrée, sortie, cache) ; la facture Anthropic fait foi.</span>
        </>
      )}
    </section>
  )
}
