// Clip Maker : feuille « Nouveau projet » d'un lien, d'un résultat de recherche ou d'un fichier importé. Fiche et
// courbe, ce que fait l'IA, validation, consigne et idées, sections repliables, puis lancement.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../../../lib/api.ts'
import { Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { errorText, useAdmin } from '../../espace/settings'
import { Pill, Progress } from '../../../ui/pill'
import { t } from '../../../lib/i18n'
import { fmtSize, originLabel } from '../../../core/apps/clip/jobs/clip.ts'
import { launchMode, launchOptions, optionsOf } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { CLIP_ERROR, canLaunch, claudeReady, clipErrorCode, isAdminSettings, quotaLines, sourceTooLong } from '../../../core/apps/clip/jobs/clip-access.ts'
import { advancedSummary, modelShort } from '../../../core/apps/clip/jobs/clip-home.ts'
import * as api from '../api'
import type { Options, SearchItem, Source } from '../api'
import { useAutoSchedule } from './AutoSchedule'
import { CLIP_ROOT, QuotaNote, joinPhrases, useLaunchSettings } from './home-parts'
import { LaunchFooter } from './LaunchFooter'
import { OptionsForm } from './Options'
import { Heatmap, SourceCard } from './SourceCard'

export type Pick = { kind: 'url'; url: string; item?: SearchItem } | { kind: 'file'; file: File }

const percent = (v: number) => Math.round(v * 100)

export function StartSheet({ pick, onClose }: { pick: Pick; onClose: () => void }) {
  const run = useAdmin()
  const nav = useNavigate()
  const [settings, reloadSettings] = useLaunchSettings()
  const [source, setSource] = useState<Source | null>(pick.kind === 'file'
    ? { kind: 'upload', title: pick.file.name.replace(/\.[^.]+$/, ''), file_name: pick.file.name, license: 'Fichier importé' } : null)
  const [opts, setOpts] = useState<Options | null>(null)
  const [probeErr, setProbeErr] = useState('')
  const [err, setErr] = useState('')
  const [sending, setSending] = useState<number | null>(null)
  const [waiting, setWaiting] = useState(false)
  const [costIds, setCostIds] = useState<string[]>([])
  const [ownFile, setOwnFile] = useState<File | null>(null)
  const ownInput = useRef<HTMLInputElement>(null)
  const abort = useRef<AbortController | null>(null)
  const file = pick.kind === 'file' ? pick.file : ownFile

  if (settings && !opts) setOpts(optionsOf(settings))
  useEffect(() => {
    if (pick.kind !== 'url') return
    let off = false
    run(() => api.probe(pick.url)).then(s => { if (!off) setSource(s) }).catch(e => { if (!off) setProbeErr(errorText(e)) })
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
        uploadId = await run(() => api.upload(file, (d, total) => setSending(d / total), abort.current?.signal, setWaiting))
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
  const origin = originUrl && <a className="small pc-link44" href={originUrl} target="_blank" rel="noreferrer">{t(originLabel(originUrl))} <Icon name="external" size={13} /></a>
  const showModel = !!(opts && admin?.has_key)
  const canFile = pick.kind === 'url' && !!source
  const advanced = showModel || canFile ? {
    summary: joinPhrases(advancedSummary({ model: showModel ? opts?.model || admin?.model : null, file: ownFile?.name, canFile })),
    content: (
      <>
        {showModel && opts && admin && (
          <label className="field">{t('Modèle pour la sélection des moments')} <span className="field-hint">{t('Prix par million de jetons, entrée / sortie.')}</span>
            <select className="select" value={opts.model || admin.model} onChange={e => setOpts({ ...opts, model: e.target.value })}>
              {admin.models.map(m => <option key={m} value={m}>{modelShort(m)}</option>)}
            </select>
          </label>
        )}
        {canFile && (
          <div className="col" style={{ gap: 6 }}>
            {ownFile
              ? <span className="row" style={{ gap: 8 }}><Pill tone="info" dot>{t('Fichier : {name} ({size})', { name: ownFile.name, size: fmtSize(ownFile.size) })}</Pill>
                  <button type="button" className="btn btn-sm btn-ghost pc-btn44" onClick={() => setOwnFile(null)} disabled={sending != null}>{t('Retirer')}</button></span>
              : <button type="button" className="btn pc-btn44" style={{ alignSelf: 'flex-start' }} onClick={() => ownInput.current?.click()}>
                  <Icon name="upload" size={16} />{t('J’ai déjà le fichier de cette vidéo')}
                </button>}
            <span className="tiny muted">{ownFile
              ? t('Votre fichier sert de vidéo ; la fiche YouTube (vues, courbe d’audience) est gardée.')
              : t('Téléchargée ailleurs ? Envoyez-la : pas de téléchargement par le serveur, la fiche YouTube est gardée.')}</span>
            <input ref={ownInput} type="file" accept="video/*" hidden onChange={e => { const f = e.target.files?.[0]; if (f) setOwnFile(f); e.target.value = '' }} />
          </div>
        )}
      </>
    ),
  } : undefined
  const reasons = [
    ...(err ? [err] : []),
    ...blocked.map(l => t(l.text, l.vars)),
    ...(auto.problems.length ? [t('Programmer automatiquement : {problem}', { problem: t(auto.problems[0]) })] : []),
  ]
  return (
    <Sheet title={t('Nouveau projet')} onClose={onClose} className="pc-sheet">
      <div className="col pc-sheet-body">
        <article className="pc-src-card">
          {source ? <SourceCard source={source}>{origin}</SourceCard>
            : item ? <SourceCard source={{ kind: 'url', title: item.title, channel: item.channel, duration: item.duration, views: item.views, thumbnail: item.thumbnail, license: item.license }}>{origin}</SourceCard>
            : !probeErr && <Skeleton h={90} />}
          {pick.kind === 'url' && !source && !probeErr && <span className="small muted">{t('Lecture de la fiche (vues, licence, moments les plus revus)…')}</span>}
          {source && <Heatmap source={source} />}
          {source && pick.kind === 'url' && !source.heatmap?.length && <span className="tiny muted">{t('Pas de courbe d’audience pour cette vidéo (trop peu vue, ou hors YouTube) : Claude s’appuiera sur le texte seul.')}</span>}
          {probeErr && <Msg kind="err">{probeErr}</Msg>}
          {tooLong && <QuotaNote line={tooLong} />}
        </article>
        {admin && !admin.has_key && (
          <Msg>{t('Sans clé Anthropic, les clips sont choisis aux pics d’audience, sans IA.')} {sending == null && <Link to={`${CLIP_ROOT}?onglet=reglages&section=key`}>{t('Ajouter une clé')}</Link>}</Msg>
        )}
        {opts ? <OptionsForm value={opts} onChange={setOpts} hasKey={hasKey} auto={auto} duration={source?.duration} advanced={advanced}
                             source={pick.kind === 'url' ? source : null} onCost={c => setCostIds(ids => [...ids, c.id])} />
          : <Skeleton h={160} />}
        <LaunchFooter label={t('Lancer le découpage')} sending={sending != null} onLaunch={start} reasons={reasons}
                      disabled={!opts || sending != null || !!tooLong || !canLaunch(settings?.quota) || auto.problems.length > 0 || (pick.kind === 'url' && !source)}>
          {sending != null && file && (
            <div className="col" style={{ gap: 6 }}>
              <Progress value={percent(sending)} max={100} label={t('Import du fichier')} />
              <span className="tiny muted">{waiting
                ? t('Serveur momentanément injoignable (mise à jour ?) : l’import reprend tout seul dès son retour.')
                : t('Import : {pct} % de {size}. Gardez la page ouverte.', { pct: percent(sending), size: fmtSize(file.size) })}</span>
            </div>
          )}
        </LaunchFooter>
      </div>
    </Sheet>
  )
}
