// Proto Cut : pièces partagées par l'accueil et la page d'un projet (courbe d'audience, réglages d'un découpage et
// programmation automatique, fiche d'une vidéo, relecture et textes de l'IA, rafraîchissement).
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ALL, PLATFORM_LABEL, creatorInfo, getAccounts, type Account, type CreatorInfo } from '../api'
import { giveToComposer } from '../composer/handoff'
import { Check } from '../composer/parts'
import { TikTokLegal } from '../composer/tiktok'
import { Avatar, Icon, Seg } from '../components/ui'
import { TIKTOK_PRIVACY } from '../format'
import { Pill, errorText, useAdmin } from '../pages/admin/shared'
import { suggest } from './api'
import { DerushChoiceField } from './Derush'
import {
  DURATIONS, LAYOUT_LABEL, SAFE_ZONES, STYLE_LABEL, autoClips, captionHits, clipFilePath, costUsd, fmtUsd, type Platform9x16, durationIndex,
  fmtCount, fmtTime, heatmapPath, isFreeLicense, licenseLabel, postText,
  type Clip, type ClipTexts, type CostSummary, type Layout, type Options, type Source, type Style, type SuggestCost, type TikTokPrivacy,
} from '../core/clip.ts'
import {
  AI_PICKED, AI_PICKED_FIELDS, AUTO_PLATFORMS, NO_KEY, SERIES_PROBLEM, accountKey, aiSettingRows, autoScheduleLine, autoSchedulePayload,
  autoScheduleProblems, clipFileName, costRows, deviceTimeZone, hasCover, launchMode, parseAutoPrefs, platformTexts, postRef,
  reviewBadge, reviewProblems, storedAutoPrefs, tiktokChoices, type AutoPrefs,
} from '../core/clip-jobs.ts'

const fill = (text: string, vars: Record<string, string | number>) => text.replaceAll(/\{(\w+)\}/g, (m, k) => k in vars ? String(vars[k]) : m)
const fmtWhen = (iso: string) => new Date(iso).toLocaleString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** Rappelle `fn` toutes les `ms` tant que `active` (et l'onglet visible). */
export function usePoll(fn: () => void, active: boolean, ms = 2000) {
  const f = useRef(fn)
  useLayoutEffect(() => { f.current = fn })
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => { if (document.visibilityState === 'visible') f.current() }, ms)
    return () => clearInterval(id)
  }, [active, ms])
}

/** Courbe « moments les plus revus » de YouTube, avec les clips choisis en bandes de couleur. */
export function Heatmap({ source, clips = [], onPick }: { source: Source; clips?: Clip[]; onPick?: (c: Clip) => void }) {
  const hm = source.heatmap || []
  const dur = source.duration || (hm.at(-1)?.[1] ?? 0)
  if (!dur || (!hm.length && !clips.length)) return null
  const W = 600, H = 70
  return (
    <figure className="pc-heat">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
           aria-label={hm.length ? 'Courbe des moments les plus revus de la vidéo' : 'Position des clips dans la vidéo'}>
        {clips.map(c => (
          <rect key={c.id} x={c.start / dur * W} width={Math.max(2, (c.end - c.start) / dur * W)} y={0} height={H}
                className="pc-heat-clip" onClick={() => onPick?.(c)}><title>{`${c.title} (${fmtTime(c.start)}–${fmtTime(c.end)})`}</title></rect>
        ))}
        {hm.length > 0 && <path d={heatmapPath(hm, dur, W, H)} className="pc-heat-area" />}
        {(source.peaks || []).slice(0, 5).map(p => <circle key={p.t} cx={p.t / dur * W} cy={H - p.value * (H - 2)} r={3.5} className="pc-heat-peak" />)}
      </svg>
      <figcaption className="row-nw tiny muted" style={{ justifyContent: 'space-between' }}>
        <span>0:00</span>
        <span>{hm.length ? 'Moments les plus revus' : 'Clips dans la vidéo'}{clips.length > 0 && ' · bandes = clips'}</span>
        <span>{fmtTime(dur)}</span>
      </figcaption>
    </figure>
  )
}

export function LicenseBadge({ license }: { license?: string | null }) {
  const l = licenseLabel(license)
  if (!l) return <Pill tone="warn">Licence inconnue</Pill>
  return <Pill tone={isFreeLicense(license) ? 'ok' : 'muted'}>{l}</Pill>
}

/** Fiche courte d'une vidéo : vignette, titre, chaîne, chiffres, licence. */
export function SourceCard({ source, thumb, children }: { source: Source; thumb?: string | null; children?: ReactNode }) {
  const img = thumb || source.thumbnail
  return (
    <div className="pc-src">
      {img ? <img className="pc-src-img" src={img} alt="" loading="lazy" /> : <span className="pc-src-img pc-src-noimg" aria-hidden="true">▶</span>}
      <div className="col" style={{ gap: 6, minWidth: 0 }}>
        <span className="strong pc-clamp2">{source.title || source.file_name || source.url}</span>
        <span className="small muted ellipsis">{[source.channel, source.extractor && source.extractor !== 'Youtube' ? source.extractor : null].filter(Boolean).join(' · ')}</span>
        <span className="row" style={{ gap: 6 }}>
          {source.duration != null && <span className="adm-tag">{fmtTime(source.duration)}</span>}
          {source.views != null && <span className="adm-tag">{fmtCount(source.views)} vues</span>}
          {source.likes != null && <span className="adm-tag">{fmtCount(source.likes)} j'aime</span>}
          <LicenseBadge license={source.license} />
        </span>
        {children}
      </div>
    </div>
  )
}

/** Réglages d'un découpage : ce que fait l'IA, nombre de clips, durées, style des sous-titres, cadrage, dérush, consignes
 *  pour Claude ; en « Clips + montage », réglages choisis par l'IA et case « Programmer automatiquement » (`auto`). */
export function OptionsForm({ value, onChange, withInstructions = true, hasKey = true, auto, duration, source, jobId, onCost }: {
  value: Options; onChange: (o: Options) => void; withInstructions?: boolean; duration?: number | null
  /** Sans clé Anthropic, « Clips + montage » et la programmation automatique sont indisponibles. */
  hasKey?: boolean
  auto?: AutoState
  /** Fiche de la vidéo : bouton « Idées de l'IA » pour la consigne. */
  source?: Source | null
  /** Projet déjà créé (« Nouvelle sélection ») : le coût des idées lui est rattaché. */
  jobId?: string
  onCost?: (c: SuggestCost) => void
}) {
  const set = (p: Partial<Options>) => onChange({ ...value, ...p })
  const di = durationIndex(value.min_sec, value.max_sec)
  const mode = launchMode(value, hasKey)
  const byAi = withInstructions && mode === 'ai'
  return (
    <div className="col" style={{ gap: 14 }}>
      {withInstructions && (
        <div className="col" style={{ gap: 8 }}>
          <span className="pc-label">Ce que fait l’IA</span>
          <div className="pc-modes" role="radiogroup" aria-label="Ce que fait l’IA">
            {([['ai', 'Clips + montage', 'L’IA fait tout : moments, durée, sous-titres, cadrage ou calques, suivi, relecture du rendu.'],
               ['simple', 'Clips seulement', 'Les meilleurs moments, cadrés simplement ; montage par l’IA à la demande, clip par clip.']] as const).map(([k, title, text]) => (
              <button key={k} type="button" role="radio" aria-checked={mode === k} className="pc-mode" disabled={k === 'ai' && !hasKey} onClick={() => set({ montage: k })}>
                <b className="small">{title}</b><span className="tiny muted">{text}</span>
              </button>
            ))}
          </div>
          {!hasKey && <span className="tiny muted">{NO_KEY}</span>}
          {mode === 'ai' && (
            <label className="field">Consigne de montage <span className="field-hint">Facultatif, pour tous les clips. Ex. : « tête en rond dans un coin, jeu en plein écran ».</span>
              <input className="input" maxLength={800} value={value.montage_instructions || ''} onChange={e => set({ montage_instructions: e.target.value })} />
            </label>
          )}
        </div>
      )}
      <label className="row-nw" style={{ gap: 10 }}>
        <input type="checkbox" role="switch" className="nt-switch" checked={value.review ?? true} onChange={e => set({ review: e.target.checked })} />
        <span className="small"><b>Je valide les moments avant le rendu</b><br /><span className="muted">{value.review ?? true
          ? 'Revue clip par clip dans le studio : vous validez, modifiez ou supprimez chaque clip ; il est créé dès qu’il est validé.'
          : 'Tout automatique : les clips sont rendus directement.'}</span></span>
      </label>
      <DerushChoiceField value={value.derush} onChange={derush => set({ derush })} />
      {byAi && <AiPicked />}
      {!byAi && <>
      <div className="field">Nombre de clips
        <Seg label="Nombre de clips" value={value.clips} options={[[0, 'Auto'], [3, '3'], [5, '5'], [8, '8'], [12, '12']]} onChange={clips => set({ clips })} />
        {value.clips === 0 && (
          <span className="field-hint">{duration
            ? `Selon la durée : ${autoClips(duration, value.min_sec)} clip${autoClips(duration, value.min_sec) > 1 ? 's' : ''} au plus pour cette vidéo (${fmtTime(duration)}). Claude ne garde que les moments qui le méritent.`
            : 'Selon la durée de la vidéo : 3 clips pour 2 min, 6 pour 10 min, 11 pour 30 min, 15 au-delà d’une heure. Claude ne garde que les moments qui le méritent.'}</span>
        )}
      </div>
      <div className="field">Durée de chaque clip
        <Seg label="Durée de chaque clip" value={di < 0 ? 'autre' : String(di)}
             options={[...DURATIONS.map(([l], i) => [String(i), l] as [string, string]), ...(di < 0 ? [['autre', `${value.min_sec}–${value.max_sec} s`] as [string, string]] : [])]}
             onChange={v => { const d = DURATIONS[Number(v)]; if (d) set({ min_sec: d[1], max_sec: d[2] }) }} />
      </div>
      <div className="field">Sous-titres
        <Seg<Style> label="Style des sous-titres" value={value.style} options={Object.entries(STYLE_LABEL) as [Style, string][]} onChange={style => set({ style })} />
        <StylePreview style={value.style} />
      </div>
      <div className="field">Cadrage 9:16
        <Seg<Layout> label="Cadrage" value={value.layout} options={(['auto', 'center', 'blur'] as Layout[]).map(l => [l, LAYOUT_LABEL[l]])} onChange={layout => set({ layout })} />
      </div>
      </>}
      {withInstructions && hasKey && (
        <label className="field">Consigne pour Claude <span className="field-hint">Facultatif. Ex. : « les moments drôles », « les conseils concrets », « en anglais ».</span>
          <textarea className="textarea" rows={2} maxLength={1000} value={value.instructions || ''} onChange={e => set({ instructions: e.target.value })} />
        </label>
      )}
      {withInstructions && hasKey && source && <Ideas source={source} jobId={jobId} onCost={onCost} onPick={instructions => set({ instructions })} />}
      {withInstructions && auto && (mode === 'ai' || !hasKey) && <AutoScheduleBox a={auto} hasKey={hasKey} license={source?.license} />}
    </div>
  )
}

/** « Clips + montage » : ces réglages sont décidés par l'IA, clip par clip. */
function AiPicked() {
  return (
    <div className="pc-ai-picks" role="group" aria-label="Réglages choisis par l’IA">
      {AI_PICKED_FIELDS.map(l => <span key={l} className="pc-ai-pick"><span className="small">{l}</span><Pill tone="info">{AI_PICKED}</Pill></span>)}
      <span className="tiny muted">Pour chaque clip, l’IA regarde ce qui est affiché (texte incrusté, score, visages…) et choisit, puis relit le rendu. Vos consignes priment.</span>
    </div>
  )
}

const AUTO_PREFS = 'pc.auto'
type CreatorState = CreatorInfo | { error: string }
const accountName = (a: Account) => a.name || (a.handle ? `@${a.handle}` : a.username ? `@${a.username}` : `${PLATFORM_LABEL[a.platform]} ${a.id}`)

/** État de la case « Programmer automatiquement » : préférences gardées sur l'appareil, comptes vidéo qui peuvent publier
 *  (lus quand la case est cochée), options des créateurs TikTok choisis, problèmes, option à envoyer. `enabled` :
 *  « Clips + montage » avec une clé, seul cas où la case compte. */
export function useAutoSchedule(enabled: boolean) {
  const run = useAdmin()
  const [prefs, setPrefs] = useState<AutoPrefs>(() => { try { return parseAutoPrefs(localStorage.getItem(AUTO_PREFS)) } catch { return parseAutoPrefs(null) } })
  useEffect(() => { try { localStorage.setItem(AUTO_PREFS, storedAutoPrefs(prefs)) } catch { /* privé */ } }, [prefs])
  const [accounts, setAccounts] = useState<Account[] | null>(null)
  const [err, setErr] = useState('')
  const [creators, setCreators] = useState<Record<number, CreatorState>>({})
  const asked = useRef(new Set<number>())
  const active = enabled && prefs.on
  useEffect(() => {
    if (!active || accounts) return
    run(() => getAccounts(ALL))
      .then(list => setAccounts(list.filter(a => (AUTO_PLATFORMS as readonly string[]).includes(a.platform) && a.can_publish && !a.needs_reconnect)))
      .catch(e => setErr(errorText(e)))
  }, [active, accounts, run])
  const chosen = active ? (accounts || []).filter(a => prefs.picked.includes(accountKey(a))) : []
  // Comptes TikTok comparés par valeur : un tableau neuf aux mêmes comptes ne relit rien.
  const tiktokKey = chosen.filter(a => a.platform === 'tiktok').map(a => a.id).join(',')
  useEffect(() => {
    for (const id of tiktokKey.split(',').filter(Boolean).map(Number)) {
      if (asked.current.has(id)) continue
      asked.current.add(id)
      creatorInfo(id).then(ci => setCreators(c => ({ ...c, [id]: ci }))).catch(e => setCreators(c => ({ ...c, [id]: { error: errorText(e) } })))
    }
  }, [tiktokKey])
  const creatorProblems = chosen.filter(a => a.platform === 'tiktok').flatMap(a => {
    const ci = creators[a.id]
    if (!ci) return []
    if ('error' in ci) return [`${accountName(a)} : ${ci.error}`]
    return ci.can_post && ci.creator ? [] : [`${accountName(a)} : ${ci.message || 'publication impossible pour le moment.'}`]
  })
  return {
    prefs, set: (p: Partial<AutoPrefs>) => setPrefs(x => ({ ...x, ...p })), active, accounts, err, chosen, creators,
    problems: active ? [...autoScheduleProblems(prefs, chosen), ...creatorProblems] : [],
    payload: () => active ? autoSchedulePayload(prefs, chosen, deviceTimeZone()) : null,
  }
}
export type AutoState = ReturnType<typeof useAutoSchedule>

/** Case « Programmer automatiquement » : comptes d'un même espace, rythme, visibilité TikTok choisie à la main. */
function AutoScheduleBox({ a, hasKey, license }: { a: AutoState; hasKey: boolean; license?: string | null }) {
  const p = a.prefs
  const head = (
    <label className="row-nw" style={{ gap: 10 }}>
      <input type="checkbox" role="switch" className="nt-switch" checked={hasKey && p.on} disabled={!hasKey} onChange={e => a.set({ on: e.target.checked })} />
      <span className="small"><b>Programmer automatiquement</b><br /><span className="muted">{!hasKey ? NO_KEY : p.on
        ? 'Relus et bons, les clips sont programmés dans les créneaux de clips libres de ces comptes, avec textes et miniature de l’IA.'
        : 'Les clips restent à programmer à la main.'}</span></span>
    </label>
  )
  if (!hasKey || !p.on) return <div className="pc-auto">{head}</div>
  const org = a.chosen[0]?.org_id ?? null
  const tiktoks = a.chosen.filter(x => x.platform === 'tiktok')
  const ready = tiktoks.map(x => a.creators[x.id]).flatMap(ci => ci && !('error' in ci) && ci.creator ? [ci.creator] : [])
  const tk = tiktokChoices(ready)
  const inline = new Set<string>([SERIES_PROBLEM.range])
  return (
    <div className="pc-auto col" style={{ gap: 12 }}>
      {head}
      <section className="col" style={{ gap: 8 }} aria-label="Comptes">
        <span className="pc-label">Comptes</span>
        {a.err && <span className="tiny field-err">{a.err}</span>}
        {!a.accounts && !a.err && <span className="tiny muted">Lecture des comptes…</span>}
        {a.accounts && !a.accounts.length && <span className="tiny muted">Aucun compte vidéo connecté : connectez TikTok, YouTube, Instagram ou Facebook dans « Comptes ».</span>}
        <div className="pc-accs">
          {(a.accounts || []).map(x => {
            const k = accountKey(x), on = p.picked.includes(k)
            const other = !on && a.chosen.length > 0 && (x.org_id ?? null) !== org
            return (
              <button key={k} type="button" className="pc-acc" aria-pressed={on} disabled={other}
                      onClick={() => a.set({ picked: on ? p.picked.filter(y => y !== k) : [...p.picked, k] })}
                      title={other ? 'Autre espace : une publication appartient à un seul espace' : undefined}>
                <Avatar src={x.avatar_url} name={accountName(x)} platform={x.platform} size="sm" />
                <span className="col" style={{ minWidth: 0 }}><b className="small pc-ellipsis">{accountName(x)}</b><span className="tiny muted">{PLATFORM_LABEL[x.platform]}{x.owner && !x.mine ? ` · ${x.owner}` : ''}</span></span>
                {on && <Icon name="check" size={16} />}
              </button>
            )
          })}
        </div>
      </section>
      <section className="col" style={{ gap: 8 }} aria-label="Rythme">
        <span className="pc-label">Rythme</span>
        <div className="pc-rhythm pc-auto-rhythm">
          <label className="field">Clips par jour
            <input className="input" type="number" inputMode="numeric" min={1} max={24} value={p.perDay} onChange={e => a.set({ perDay: Math.max(1, Math.min(24, Number(e.target.value) || 1)) })} />
          </label>
          <label className="field">De<input className="input" type="time" value={p.from} onChange={e => a.set({ from: e.target.value })} /></label>
          <label className="field">À<input className="input" type="time" value={p.to} onChange={e => a.set({ to: e.target.value })} /></label>
        </div>
        {a.problems.includes(SERIES_PROBLEM.range) && <span className="tiny field-err">{SERIES_PROBLEM.range}</span>}
        <span className="tiny muted">Heures de cet appareil ({deviceTimeZone()}). Seuls les clips déjà programmés sur ces comptes comptent pour trouver les créneaux libres.</span>
      </section>
      {tiktoks.length > 0 && (
        <section className="col" style={{ gap: 8 }} aria-label="TikTok">
          <span className="pc-label">TikTok</span>
          {tiktoks.some(x => !a.creators[x.id]) && <span className="tiny muted">Lecture des options du compte TikTok…</span>}
          <label className="field">Qui peut voir les clips
            <select className="select" value={p.privacy} onChange={e => a.set({ privacy: e.target.value as TikTokPrivacy })}>
              <option value="" disabled>Choisir…</option>
              {tk.privacy.map(v => <option key={v} value={v}>{TIKTOK_PRIVACY[v] || v}</option>)}
            </select>
          </label>
          <div className="row" style={{ gap: 4, columnGap: 20 }}>
            <Check label="Commentaires" checked={!tk.commentOff && p.comment} disabled={tk.commentOff} onChange={comment => a.set({ comment })} />
            <Check label="Duos" checked={!tk.duetOff && p.duet} disabled={tk.duetOff} onChange={duet => a.set({ duet })} />
            <Check label="Collages" checked={!tk.stitchOff && p.stitch} disabled={tk.stitchOff} onChange={stitch => a.set({ stitch })} />
          </div>
          <Check label="Contenu généré par IA" hint="TikTok affiche l’étiquette « Généré par IA »." checked={p.aigc} onChange={aigc => a.set({ aigc })} />
          <span className="tiny muted"><TikTokLegal branded={false} /></span>
        </section>
      )}
      {license !== undefined && !isFreeLicense(license) && <span className="tiny muted">Vidéo d’un tiers ({licenseLabel(license) || 'licence inconnue'}) : vérifiez que vous avez le droit de la publier.</span>}
      {a.problems.filter(x => !inline.has(x)).map(x => <span key={x} className="tiny field-err">{x}</span>)}
    </div>
  )
}

/** Aperçu du style de sous-titres sur une image neutre. */
export function StylePreview({ style }: { style: Style }) {
  return (
    <span className={`pc-style pc-style-${style}`} aria-hidden="true">
      {style === 'sobre' ? <span>On va voir ça ensemble</span>
        : style === 'pop' ? <span>ON <b>VA</b></span>
        : <span>ON <b>VA</b> VOIR</span>}
    </span>
  )
}

/** « ✨ Idées de l'IA » : Claude lit le titre, la description, les chapitres et la miniature, et propose des consignes. */
function Ideas({ source, onPick, jobId, onCost }: { source: Source; onPick: (instruction: string) => void; jobId?: string; onCost?: (c: SuggestCost) => void }) {
  const run = useAdmin()
  const [items, setItems] = useState<{ label: string; instruction: string }[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [cost, setCost] = useState(0)
  const ask = async () => {
    setBusy(true); setErr('')
    try {
      const r = await run(() => suggest(source, jobId))
      setItems(r.items); setCost(c => c + (costUsd(r.cost) ?? 0)); onCost?.(r.cost)
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      <button type="button" className="btn btn-sm pc-ideas-btn" onClick={ask} disabled={busy}>
        {busy ? <><span className="pc-spin pc-spin-sm" aria-hidden="true" />Claude regarde la vidéo…</> : items ? '✨ Autres idées' : '✨ Idées de l’IA pour cette vidéo'}
      </button>
      {err && <span className="small field-err">{err}</span>}
      {cost > 0 && <span className="tiny muted">Idées : {fmtUsd(cost)}</span>}
      {items && (
        <div className="pc-ideas" role="list" aria-label="Idées de consignes">
          {items.map(i => (
            <button key={i.instruction} type="button" role="listitem" className="pc-idea" onClick={() => onPick(i.instruction)} title={i.instruction}>
              <span className="strong small">{i.label}</span><span className="tiny muted">{i.instruction}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Coût de Claude pour un projet (ou au total) : montant, et détail par modèle et par outil. */
export function CostCard({ costs, tools, title = 'Coût IA de ce projet' }: { costs?: CostSummary | null; tools?: Record<string, string>; title?: string }) {
  if (!costs || !costs.calls) return null
  return (
    <div className="card col pc-cost" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span className="strong small">{title}</span>
        <span className="pc-cost-total">{fmtUsd(costs.usd)}</span>
      </div>
      <div className="pc-cost-rows">
        {costRows(costs, tools).map(r => r.kind === 'model'
          ? <span key={`m${r.key}`} className="pc-cost-row"><span>{r.label}</span><span className="muted tiny">{r.calls} appel{r.calls > 1 ? 's' : ''} · {Math.round((r.input ?? 0) / 1000)} k + {Math.round((r.output ?? 0) / 1000)} k jetons</span><b>{fmtUsd(r.usd)}</b></span>
          : <span key={`t${r.key}`} className="pc-cost-row muted"><span>{r.label}</span><span className="tiny">{r.calls} appel{r.calls > 1 ? 's' : ''}</span><span>{fmtUsd(r.usd)}</span></span>)}
      </div>
    </div>
  )
}

/** Emplacement des sous-titres et de l'accroche sur une image 9:16, avec les zones recouvertes par TikTok, Reels, Shorts. */
export function PlacementFrame({ value, onChange }: {
  value: { sub_bottom: number; sub_side: number; hook_top: number }
  onChange: (v: { sub_bottom: number; sub_side: number; hook_top: number }) => void
}) {
  const [safe, setSafe] = useState<Platform9x16[]>(['tiktok', 'reels', 'shorts'])
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value.sub_bottom, value.sub_side, value.hook_top]) // eslint-disable-line react-hooks/exhaustive-deps -- value comparé champ par champ : un objet neuf aux mêmes valeurs n'écrase pas la saisie en cours
  const hits = safe.filter(p => captionHits(v.sub_bottom, v.sub_side, p))
  const commit = (next: typeof v) => { setV(next); onChange(next) }
  return (
    <div className="pc-place">
      <div className="pc-ed-preview pc-place-frame">
        <span className="pc-place-bg" aria-hidden="true" />
        <span className="pc-ed-hook" style={{ top: `${v.hook_top * 100}%` }}>Accroche du clip</span>
        <span className="pc-ed-cap pc-style-karaoke" style={{ bottom: `${(1 - v.sub_bottom) * 100}%`, left: `${v.sub_side * 100}%`, right: `${v.sub_side * 100}%` }}>
          <span>ON </span><span className="on">VA </span><span>VOIR ÇA</span>
        </span>
        {safe.map(p => SAFE_ZONES[p].zones.map((z, i) => (
          <span key={`${p}${i}`} className={`pc-safe pc-safe-${p}`} style={{ left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%` }} />
        )))}
      </div>
      <div className="col" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ gap: 6 }}>
          {(Object.keys(SAFE_ZONES) as Platform9x16[]).map(p => (
            <button key={p} type="button" className="chip" aria-pressed={safe.includes(p)}
                    onClick={() => setSafe(s => s.includes(p) ? s.filter(x => x !== p) : [...s, p])}>Zones {SAFE_ZONES[p].label}</button>
          ))}
        </div>
        {hits.length > 0
          ? <Pill tone="warn" dot>Les sous-titres passent sous l’interface de {hits.map(p => SAFE_ZONES[p].label).join(', ')}</Pill>
          : <Pill tone="ok" dot>Sous-titres hors des zones cochées</Pill>}
        <label className="field">Bas des sous-titres <span className="field-hint">{Math.round(v.sub_bottom * 100)} % depuis le haut</span>
          <input type="range" min={0.4} max={0.95} step={0.01} value={v.sub_bottom} onChange={e => setV({ ...v, sub_bottom: Number(e.target.value) })} onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
        </label>
        <label className="field">Marges gauche et droite <span className="field-hint">{Math.round(v.sub_side * 100)} % de chaque côté</span>
          <input type="range" min={0} max={0.3} step={0.01} value={v.sub_side} onChange={e => setV({ ...v, sub_side: Number(e.target.value) })} onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
        </label>
        <label className="field">Haut de l’accroche <span className="field-hint">{Math.round(v.hook_top * 100)} % depuis le haut</span>
          <input type="range" min={0} max={0.6} step={0.01} value={v.hook_top} onChange={e => setV({ ...v, hook_top: Number(e.target.value) })} onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
        </label>
        <span className="tiny muted">Zones approximatives (les applis les changent de temps en temps). Réglable aussi clip par clip dans l’éditeur.</span>
      </div>
    </div>
  )
}

/** Ouvre le clip créé dans « Nouvelle publication » (comptes et heure choisis là-bas). */
export function ScheduleButton({ job, clip, disabled }: { job: { id: string }; clip: Clip; disabled: boolean }) {
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const r = await fetch(clipFilePath(job.id, clip.id, 'clip.mp4', clip.rendered_at), { credentials: 'same-origin' })
      if (!r.ok) throw new Error(`Clip indisponible (${r.status})`)
      const name = `${clipFileName(clip.title)}.mp4`
      giveToComposer({ file: new File([await r.blob()], name, { type: 'video/mp4' }), title: clip.title || 'Clip',
                       caption: postText(clip.caption || '', clip.hashtags || []), ref: postRef(job.id, clip.id) })
      nav('/nouvelle?depuis=proto-cut')
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  return (
    <>
      <button type="button" className="btn btn-sm" disabled={disabled || busy} onClick={go} title="Ouvrir dans « Nouvelle publication » pour choisir les comptes et l’heure">
        <Icon name="calendar" size={16} />{busy ? 'Préparation…' : 'Programmer'}
      </button>
      {err && <span className="tiny field-err">{err}</span>}
    </>
  )
}

/** Relecture par l'IA, miniature et programmation automatique d'un clip (carte du projet et studio). */
export function AiClipStatus({ jobId, clip }: { jobId: string; clip: Clip }) {
  const badge = reviewBadge(clip.ai_review)
  const problems = reviewProblems(clip.ai_review)
  const line = autoScheduleLine(clip.auto_schedule)
  const cover = hasCover(clip) ? clip.cover : null
  if (!badge && !line && !cover) return null
  return (
    <div className="pc-ai-status">
      {cover && (
        <a className="pc-cover" href={clipFilePath(jobId, clip.id, 'cover.jpg', clip.rendered_at)} target="_blank" rel="noreferrer" title="Miniature choisie par l’IA">
          <img src={clipFilePath(jobId, clip.id, 'cover.jpg', clip.rendered_at)} alt={`Miniature : ${cover.text}`} width={54} height={96} loading="lazy" />
        </a>
      )}
      <div className="col" style={{ gap: 4, minWidth: 0 }}>
        {badge && <span className="row"><Pill tone={badge.tone} dot>{badge.label}</Pill></span>}
        {problems.length > 0 && (
          <ul className="pc-review">{problems.map((x, i) => <li key={i} className="tiny"><b>{x.label}</b>{x.detail ? ` : ${x.detail}` : ''}</li>)}</ul>
        )}
        {line && <span className={`tiny ${line.tone === 'danger' ? 'status-danger' : line.tone === 'warn' ? 'status-warn' : 'muted'}`}>{fill(line.text, { ...line.vars, date: line.at ? fmtWhen(line.at) : '' })}</span>}
      </div>
    </div>
  )
}

/** Réglages choisis par l'IA pour un clip, avec leur raison. */
export function AiSettingsList({ clip }: { clip: Clip }) {
  const rows = aiSettingRows(clip.ai_settings)
  if (!rows.length) return null
  return (
    <section className="pc-an card col" style={{ gap: 8 }} aria-label="Réglages choisis par l’IA">
      <span className="strong">Réglages choisis par l’IA</span>
      <ul className="pc-ai-rows">
        {rows.map(r => <li key={r.key}><span className="small"><b>{r.label}</b> : {fill(r.value.text, r.value.vars)}</span>{r.reason && <span className="tiny muted">{r.reason}</span>}</li>)}
      </ul>
    </section>
  )
}

/** Textes de chaque plateforme écrits par l'IA (programmation automatique). */
export function PlatformTexts({ texts }: { texts?: ClipTexts }) {
  const list = platformTexts(texts)
  if (!list.length) return null
  return (
    <section className="col" style={{ gap: 8 }} aria-label="Textes par plateforme">
      <span className="pc-label">Textes par plateforme (IA)</span>
      {list.map(x => (
        <div key={x.platform} className="pc-texts card col" style={{ gap: 4 }}>
          <b className="small">{x.label}</b>
          {x.fields.map(f => <span key={f.label} className="small"><span className="muted">{f.label} : </span>{f.value}</span>)}
        </div>
      ))}
    </section>
  )
}
