// Clip Maker, onglet « Réglages » (admins de CM) : clé Anthropic et modèles, découpage par défaut, emplacement des
// sous-titres, Whisper, dépenses IA (par personne comprises), limites des invités, relais du PC, accès à YouTube,
// récupération des streams Twitch.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Msg, Seg, Skeleton } from '../components/ui'
import { Pill, errorText, useAdmin } from '../pages/admin/shared'
import { APPS } from '../core/apps.ts'
import * as api from './api'
import type { Costs, GuestLimitKey, Settings, Status } from './api'
import { fmtUsd, modelOption } from '../core/clip.ts'
import { TOOL_LABEL, WHISPER_LABEL, cookieLines, costRows, optionsOf } from '../core/clip-jobs.ts'
import { GUEST_LIMITS, costUserLabel, guestLimitValue, isAdminSettings } from '../core/clip-access.ts'
import { CostCard, OptionsForm, PlacementFrame } from './parts'
import TwitchSection from './TwitchSection'

const fill = (text: string, vars: Record<string, string | number>) => text.replaceAll(/\{(\w+)\}/g, (m, k) => k in vars ? String(vars[k]) : m)
type Save = (patch: Parameters<typeof api.saveSettings>[0], ok?: string) => Promise<boolean>

export default function SettingsTab() {
  const run = useAdmin()
  const [s, setS] = useState<Settings | null>(null)
  const [denied, setDenied] = useState('')
  const [status, setStatus] = useState<Status | null>(null)
  const [key, setKey] = useState('')
  const [cookies, setCookies] = useState('')
  const [proxy, setProxy] = useState('')
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err' | 'info'; text: string } | null>(null)
  const [busyKey, setBusyKey] = useState(false)
  useEffect(() => {
    run(api.getSettings).then(x => { if (isAdminSettings(x)) setS(x); else setDenied('Réglages réservés aux admins de CM.') }).catch(e => setDenied(errorText(e)))
    run(api.getStatus).then(setStatus).catch(() => {})
  }, [run])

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
  if (denied) return <Msg kind="err">{denied}</Msg>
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
        <label className="field">Modèle : idées de consignes et textes par plateforme <span className="field-hint">Petites tâches (titre, description, légendes) : Haiku suffit et coûte ~40 fois moins.</span>
          <select className="select" value={s.model_suggest} onChange={e => save({ model_suggest: e.target.value })}>
            {s.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
          </select>
        </label>
        <label className="field">Modèle : montage par calques <span className="field-hint">Regarde 5 images de chaque moment et place les calques (tête, jeu, objet suivi) : Sonnet par défaut.</span>
          <select className="select" value={s.model_montage} onChange={e => save({ model_montage: e.target.value })}>
            {s.models.map(m => <option key={m} value={m}>{modelOption(m)}</option>)}
          </select>
        </label>
        <label className="field">Modèle : réglages choisis par l’IA, relecture et miniature <span className="field-hint">Regarde des images de la vidéo et des clips rendus (« Clips + montage ») : Sonnet par défaut.</span>
          <select className="select" value={s.model_review} onChange={e => save({ model_review: e.target.value })}>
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
        <OptionsForm value={optionsOf(s)} withInstructions={false} onChange={o => save({ review: o.review, clips: o.clips, min_sec: o.min_sec, max_sec: o.max_sec, style: o.style, layout: o.layout, derush: o.derush })} />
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

      <GuestLimits s={s} save={save} />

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
        {cookies && <span className="tiny muted">{cookieLines(cookies).length} cookies lus.</span>}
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

      <TwitchSection />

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

/** Relais par le PC : YouTube refuse les serveurs, pas la connexion du PC (claude-cloud, scripts/relais_video.py). */
function PcRelay({ s, save }: { s: Settings; save: Save }) {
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

/** Dépenses de Claude : total, par modèle, par outil, 30 derniers jours, par personne, et les projets qui ont coûté. */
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
          {c.users.length > 0 && (
            <div className="col" style={{ gap: 6 }}>
              <span className="pc-label" id="pc-cost-users">Par personne</span>
              <ul className="pc-cost-jobs" aria-labelledby="pc-cost-users">
                {c.users.map(u => {
                  const l = costUserLabel(u)
                  return (
                    <li key={u.user_id ?? 'aucune'}><span className="ellipsis">{'name' in l ? l.name : fill(l.text, l.vars)}</span>
                      <span className="tiny muted">{u.calls} appel{u.calls > 1 ? 's' : ''}</span><b className="small">{fmtUsd(u.usd)}</b></li>
                  )
                })}
              </ul>
            </div>
          )}
          {c.jobs.length > 0 && (
            <ul className="pc-cost-jobs" aria-label="Par projet">
              {c.jobs.map(j => (
                <li key={j.id}><Link to={`${APPS.clip.siteHome}/${j.id}`} className="ellipsis">{j.title || j.id}</Link>
                  <span className="tiny muted">{costRows(j).filter(r => r.kind === 'model').map(r => r.label).join(', ')}</span><b className="small">{fmtUsd(j.usd)}</b></li>
              ))}
            </ul>
          )}
          <span className="tiny muted">Estimation aux prix publics de l’API (entrée, sortie, cache) ; la facture Anthropic fait foi.</span>
        </>
      )}
    </section>
  )
}

/** Limites des personnes qui ont Clip sans être admins de CM ; enregistrées à la sortie du champ, appliquées dès la
 *  requête suivante. */
function GuestLimits({ s, save }: { s: Settings; save: Save }) {
  const saveLimit = (key: GuestLimitKey, v: number) => {
    const patch: Partial<Settings> = {}
    patch[key] = v
    return save(patch)
  }
  return (
    <section className="card col" aria-labelledby="pc-guests">
      <h2 id="pc-guests" className="pc-h2">Limites des invités</h2>
      <p className="small muted">Pour chaque personne à qui l’app Clip est ouverte sans être admin de CM (Administration → Utilisateurs).
        Les admins n’ont aucune limite.</p>
      <div className="pc-limits">
        {GUEST_LIMITS.map(l => (
          <GuestLimitField key={`${l.key}:${s[l.key]}`} def={l} value={s[l.key]} onSave={v => saveLimit(l.key, v)} />
        ))}
      </div>
    </section>
  )
}

function GuestLimitField({ def, value, onSave }: { def: (typeof GUEST_LIMITS)[number]; value: number; onSave: (v: number) => void }) {
  const [text, setText] = useState(String(value))
  const [bad, setBad] = useState(false)
  const commit = () => {
    const v = guestLimitValue(def.key, text)
    setBad(v == null)
    if (v != null && v !== value) onSave(v)
  }
  return (
    <label className="field">{def.label} <span className="field-hint">{def.hint}</span>
      <input className="input" type="number" inputMode="numeric" min={def.min} max={def.max} step={1} value={text} aria-invalid={bad}
             onChange={e => setText(e.target.value)} onBlur={commit} onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }} />
      {bad && <span className="tiny field-err">Un nombre entier de {def.min} à {def.max}.</span>}
    </label>
  )
}
