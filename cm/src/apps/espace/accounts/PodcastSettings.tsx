// Réglages d'une émission de podcast, dans la fiche de son compte (Mes réseaux) : adresse du flux à copier, inscription
// sur les plateformes d'écoute, aperçu du flux, réglages de l'émission (propriétaire seulement : le serveur refuse les
// autres), écoutes par jour et par appli, puis ses épisodes (PodcastEpisodes.tsx). Un épisode naît d'une publication
// (Nouvelle publication) ; ici, on le modifie ou on le retire du flux.
import { useEffect, useMemo, useState } from 'react'
import { getFeedPreview, getShow, getShowStats, updateShow, type FeedPreview } from './podcasts-api'
import { Icon, Msg, Seg, Sheet, Skeleton } from '../../../ui/ui'
import {
  CLIENT_LABEL, DIRECTORIES, categoryLabel, listingUrlOk, type DirectoryId, type PodcastShow, type PodcastStats,
} from '../../../core/apps/content/composer/podcast.ts'
import { fmtDate } from '../../../lib/format'
import { getLang, t } from '../../../lib/i18n'
import { useLoad } from '../../../lib/session'
import { PodcastEpisodes } from './PodcastEpisodes'
import { ShowForm } from './ShowForm'
import './podcasts.css'

function CopyFeed({ url }: { url: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard.writeText(url); setCopied(true); window.setTimeout(() => setCopied(false), 1500) } catch { /* presse-papiers refusé */ }
  }
  return (
    <div className="pod-feed">
      <code className="ellipsis" title={url}>{url}</code>
      <button type="button" className="btn btn-sm" onClick={copy}><Icon name={copied ? 'check' : 'link'} size={16} />{copied ? t('Adresse copiée') : t('Copier l’adresse du flux')}</button>
    </div>
  )
}

/** Inscription sur les plateformes d'écoute : lien et étapes par plateforme ; le propriétaire note l'adresse de
 *  l'émission une fois acceptée. */
function DirectoriesSheet({ show, owner, onClose, onSaved }: { show: PodcastShow; owner: boolean; onClose: () => void; onSaved: () => void }) {
  const [urls, setUrls] = useState<Partial<Record<DirectoryId, string>>>(show.listings || {})
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState<DirectoryId | null>(null)
  const save = async (id: DirectoryId) => {
    const url = (urls[id] || '').trim()
    if (url && !listingUrlOk(url)) { setErr(t('Adresse de l’émission : https:// obligatoire.')); return }
    setErr('')
    try { await updateShow(show.id, { listings: { [id]: url || null } }); onSaved(); setSaved(id) }
    catch (e) { setErr((e as Error).message) }
  }
  return (
    <Sheet title={t('Inscrire sur les plateformes')} onClose={onClose} className="pod-sheet">
      <div className="col" style={{ gap: 14 }}>
        <p className="small muted" style={{ margin: 0 }}>
          {t('Une seule fois par plateforme : collez l’adresse du flux, elles relèvent ensuite chaque nouvel épisode toutes seules.')}
        </p>
        <CopyFeed url={show.feed_url} />
        {(show.published || 0) === 0 && <Msg kind="info">{t('Publiez d’abord au moins un épisode : les plateformes refusent un flux vide.')}</Msg>}
        {err && <Msg kind="err">{err}</Msg>}
        {DIRECTORIES.map(d => (
          <section key={d.id} className="card pod-dir" aria-labelledby={`dir-${d.id}`}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h3 id={`dir-${d.id}`} style={{ margin: 0, fontSize: 16 }}>{d.name}</h3>
              {show.listings?.[d.id] ? <a className="btn btn-sm" href={show.listings[d.id]} target="_blank" rel="noreferrer"><Icon name="check" size={16} />{t('Voir l’émission')}</a>
                : <a className="btn btn-sm btn-primary" href={d.url} target="_blank" rel="noreferrer"><Icon name="external" size={16} />{t('S’inscrire')}</a>}
            </div>
            <ol className="small pod-steps">{d.steps.map(s => <li key={s}>{t(s)}</li>)}</ol>
            <p className="tiny muted" style={{ margin: 0 }}>{t(d.delay)}</p>
            {owner && (
              <form className="row" style={{ gap: 8 }} onSubmit={e => { e.preventDefault(); save(d.id) }}>
                <input className="input grow" type="url" aria-label={t('Adresse de l’émission sur {name}', { name: d.name })} placeholder={d.example}
                       value={urls[d.id] || ''} onChange={e => { setUrls(u => ({ ...u, [d.id]: e.target.value })); setSaved(null) }} />
                <button className="btn btn-sm">{saved === d.id ? t('Enregistrée') : t('Enregistrer')}</button>
              </form>
            )}
          </section>
        ))}
      </div>
    </Sheet>
  )
}

function FeedSheet({ id, onClose }: { id: number; onClose: () => void }) {
  const [data, setData] = useState<FeedPreview | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getFeedPreview(id).then(setData).catch(e => setErr((e as Error).message)) }, [id])
  return (
    <Sheet title={t('Aperçu du flux')} onClose={onClose} className="pod-sheet pod-sheet-wide">
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={200} />}
      {data && (
        <div className="col" style={{ gap: 12 }}>
          <CopyFeed url={data.feed_url} />
          {data.missing.length > 0
            ? <Msg kind="err"><strong>{t('Avant l’inscription :')}</strong><ul className="pod-missing">{data.missing.map(m => <li key={m}>{t(m)}</li>)}</ul></Msg>
            : <Msg kind="ok">{t('Le flux a tout ce que demandent Apple et Spotify.')}</Msg>}
          <p className="tiny muted" style={{ margin: 0 }}>
            {t('{p} épisode(s) dans le flux, {s} programmé(s). Les plateformes le relisent toutes les quelques heures.', { p: data.published, s: data.scheduled })}
          </p>
          <pre className="pod-xml" tabIndex={0}>{data.xml}</pre>
        </div>
      )}
    </Sheet>
  )
}

function Bars({ days }: { days: PodcastStats['by_day'] }) {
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

/** Écoutes comptées par Chapote (les plateformes d'écoute n'ont pas d'API de statistiques pour un flux hébergé
 *  ailleurs) : par jour sur la période, et par appli. */
function Listens({ stats, days, setDays }: { stats: PodcastStats | null; days: number; setDays: (n: number) => void }) {
  const clients = Object.entries(stats?.clients || {}).sort((a, b) => b[1] - a[1])
  return (
    <section className="card col acc-panel-card" aria-labelledby="pod-listens">
      <div className="row between" style={{ gap: 8 }}>
        <h3 id="pod-listens" className="acc-panel-h">{t('Écoutes')}</h3>
        <Seg label={t('Période')} value={days} onChange={setDays} options={[[7, t('{n} j', { n: 7 })], [30, t('{n} j', { n: 30 })], [90, t('{n} j', { n: 90 })]]} />
      </div>
      {!stats ? <Skeleton h={120} /> : (
        <>
          <div className="row small" style={{ gap: 16 }}>
            <span><strong>{stats.period}</strong> {t('écoute(s) sur la période')}</span>
            <span className="muted">{t('{n} au total', { n: stats.total })}</span>
          </div>
          <Bars days={stats.by_day} />
          {clients.length > 0 && (
            <div className="row tiny" style={{ gap: 6 }} aria-label={t('Écoutes par appli')}>
              {clients.map(([k, n]) => <span key={k} className="ptag">{t(CLIENT_LABEL[k] || CLIENT_LABEL.other)} · {n}</span>)}
            </div>
          )}
          <p className="tiny muted" style={{ margin: 0 }}>{t('Comptées par Chapote : une par personne et par épisode sur 24 h, robots exclus.')}</p>
        </>
      )}
    </section>
  )
}

/** Réglages, image et inscriptions : propriétaire seul (`can_manage` du serveur, sinon `can_edit` d'une API qui ne
 *  l'envoie pas) ; les membres « Peut publier » modifient ou retirent les épisodes (`can_edit`). `onChanged` : réglages
 *  enregistrés (nom et image du compte). */
export default function PodcastSettings({ id, onChanged }: { id: number; onChanged: (text: string) => void }) {
  const data = useLoad(() => getShow(id), [id])
  const [days, setDays] = useState(30)
  const stats = useLoad(() => getShowStats(id, days), [id, days])
  const [sheet, setSheet] = useState<null | 'edit' | 'dirs' | 'feed'>(null)
  const show = data.data
  const preparing = useMemo(() => (show?.episodes || []).some(e => e.state === 'processing' || e.state === 'receiving'), [show])
  useEffect(() => {   // son en préparation : l'émission est relue toutes les 5 s
    if (!preparing) return
    const h = window.setInterval(() => data.reload(), 5000)
    return () => window.clearInterval(h)
  }, [preparing]) // eslint-disable-line react-hooks/exhaustive-deps -- data change à chaque rendu : l'intervalle ne suit que preparing
  if (data.error) return <Msg kind="err">{data.error}</Msg>
  if (!show) return <Skeleton h={160} n={2} />
  const owner = !!(show.can_manage ?? show.can_edit)
  const listed = DIRECTORIES.filter(d => show.listings?.[d.id])
  const reload = () => { data.reload(); stats.reload() }
  return (
    <>
      <section className="card col acc-panel-card" aria-labelledby="pod-show">
        <h3 id="pod-show" className="acc-panel-h">{t('Émission')}</h3>
        <p className="small muted" style={{ margin: 0 }}>{show.author} · {show.categories.map(c => categoryLabel(c, getLang())).join(', ')}</p>
        <CopyFeed url={show.feed_url} />
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => setSheet('dirs')}><Icon name="share" size={16} />{t('Inscrire sur les plateformes')}</button>
          <button type="button" className="btn btn-sm" onClick={() => setSheet('feed')}><Icon name="eye" size={16} />{t('Aperçu du flux')}</button>
          {owner && <button type="button" className="btn btn-sm" onClick={() => setSheet('edit')}><Icon name="edit" size={16} />{t('Modifier l’émission')}</button>}
        </div>
        {listed.length > 0 && (
          <div className="row tiny" style={{ gap: 6 }}>
            <span className="muted">{t('Sur :')}</span>
            {listed.map(d => <a key={d.id} className="ptag" href={show.listings[d.id]} target="_blank" rel="noreferrer">{d.name}</a>)}
          </div>
        )}
        {!show.image_url && <Msg kind="info">{owner ? t('Ajoutez l’image de l’émission (Modifier l’émission) : Apple et Spotify la demandent.') : t('L’émission n’a pas encore d’image : Apple et Spotify la demandent.')}</Msg>}
        {!owner && <p className="tiny muted" style={{ margin: 0 }}>{t('Seul le propriétaire de l’émission modifie ses réglages et ses inscriptions.')}</p>}
      </section>
      <Listens stats={stats.data} days={days} setDays={setDays} />
      <PodcastEpisodes show={show} episodes={show.episodes || []} canEdit={!!show.can_edit} listens={stats.data?.episodes || []} onChanged={reload} />
      {sheet === 'edit' && <ShowForm show={show} onClose={() => setSheet(null)} onDone={() => { setSheet(null); reload(); onChanged(t('Émission enregistrée.')) }} />}
      {sheet === 'dirs' && <DirectoriesSheet show={show} owner={owner} onClose={() => setSheet(null)} onSaved={() => data.reload()} />}
      {sheet === 'feed' && <FeedSheet id={show.id} onClose={() => setSheet(null)} />}
    </>
  )
}
