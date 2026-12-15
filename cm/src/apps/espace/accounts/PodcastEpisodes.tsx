// Épisodes d'une émission, dans la fiche de son compte : état, date, durée, écoutes ; « Modifier » (textes, numéros,
// type, image, transcription ; le son ne change pas), « Retirer du flux » (le guid n'est jamais réutilisé). Un épisode
// naît d'une publication : en échec, il se relance depuis le planning ; seul un épisode sans publication relance ici la
// préparation de son son.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  deleteEpisode, deleteEpisodeImage, deleteTranscript, privateAudioUrl, putEpisodeImage, putTranscript, retryAudio, updateEpisode,
} from './podcasts-api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Sheet } from '../../../ui/ui'
import {
  DESCRIPTION_MAX, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, EPISODE_TYPES, TITLE_MAX, TRANSCRIPT_FORMATS,
  episodeProblems, formatDuration, imageSideOk, type EpisodeState, type EpisodeType, type PodcastEpisode, type PodcastShow,
  type PodcastStats,
} from '../../../core/apps/content/composer/podcast.ts'
import { fmtDateTime, fmtSize } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { imageSide } from './ShowForm'
import './podcasts.css'

const STATE_TONE: Record<EpisodeState, string> = {
  published: 'pod-ok', scheduled: 'pod-info', draft: 'pod-muted', receiving: 'pod-info', processing: 'pod-info',
  error: 'pod-err', deleted: 'pod-muted',
}

/** L'épisode vient d'une publication : sa cible du planning le publie et le relance. */
const fromPost = (ep: PodcastEpisode) => ep.source?.kind === 'post'

function EditSheet({ ep, onClose, onDone }: { ep: PodcastEpisode; onClose: () => void; onDone: (msg: string) => void }) {
  const [title, setTitle] = useState(ep.title)
  const [description, setDescription] = useState(ep.description)
  const [number, setNumber] = useState(ep.episode_number != null ? String(ep.episode_number) : '')
  const [season, setSeason] = useState(ep.season_number != null ? String(ep.season_number) : '')
  const [type, setType] = useState<EpisodeType>(ep.episode_type)
  const [explicit, setExplicit] = useState<'' | 'yes' | 'no'>(ep.explicit == null ? '' : ep.explicit ? 'yes' : 'no')
  const [image, setImage] = useState<File | null>(null)
  const [transcript, setTranscript] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const toNum = (s: string) => (s.trim() ? Number(s) : null)
  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setBusy(true); setErr('')
    try { await fn(); onDone(msg) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const save = async () => {
    const problems = episodeProblems({ title, description, episode_number: toNum(number), season_number: toNum(season), episode_type: type })
    if (problems.length) { setErr(t(EPISODE_PROBLEM_TEXT[problems[0]])); return }
    if (image) {
      const { w, h } = await imageSide(image).catch(() => ({ w: 0, h: 0 }))
      if (!imageSideOk(w, h)) { setErr(t('Image : carré de 1 400 à 3 000 px (celle-ci fait {w} × {h}).', { w, h })); return }
    }
    await run(async () => {
      await updateEpisode(ep.id, { title, description, episode_number: toNum(number), season_number: toNum(season), episode_type: type,
        explicit: explicit ? explicit === 'yes' : null })
      if (image) await putEpisodeImage(ep.id, image)
      if (transcript) {
        const ext = (/\.([a-z0-9]+)$/i.exec(transcript.name)?.[1] || 'txt').toLowerCase()
        await putTranscript(ep.id, transcript, TRANSCRIPT_FORMATS.includes(ext) ? ext : 'txt')
      }
    }, t('Épisode enregistré.'))
  }
  return (
    <Sheet title={t('Modifier l’épisode')} onClose={onClose} className="pod-sheet">
      <form className="col" style={{ gap: 14 }} onSubmit={e => { e.preventDefault(); save() }}>
        <label className="field">{t('Titre')}
          <input className="input" required maxLength={TITLE_MAX} value={title} onChange={e => setTitle(e.target.value)} />
        </label>
        <label className="field">{t('Description')}
          <textarea className="input" required rows={4} maxLength={DESCRIPTION_MAX} value={description} onChange={e => setDescription(e.target.value)} />
        </label>
        <div className="pod-grid3">
          <label className="field">{t('N° d’épisode')}
            <input className="input" type="number" min={1} max={100000} value={number} onChange={e => setNumber(e.target.value)} />
          </label>
          <label className="field">{t('Saison')}
            <input className="input" type="number" min={1} max={100000} value={season} onChange={e => setSeason(e.target.value)} />
          </label>
          <label className="field">{t('Type')}
            <select className="input" value={type} onChange={e => setType(e.target.value as EpisodeType)}>
              {EPISODE_TYPES.map(x => <option key={x} value={x}>{t(EPISODE_TYPE_LABEL[x])}</option>)}
            </select>
          </label>
        </div>
        <label className="field">{t('Contenu explicite')}
          <select className="input" value={explicit} onChange={e => setExplicit(e.target.value as typeof explicit)}>
            <option value="">{t('Comme l’émission')}</option><option value="yes">{t('Oui')}</option><option value="no">{t('Non')}</option>
          </select>
        </label>
        <details>
          <summary className="small">{t('Image et transcription (facultatives)')}</summary>
          <div className="col" style={{ gap: 10, marginTop: 10 }}>
            <label className="field">{t('Image de l’épisode')} <span className="field-hint">{t('Carré de 1 400 à 3 000 px ; sinon celle de l’émission.')}</span>
              <input className="input" type="file" accept="image/jpeg,image/png" onChange={e => setImage(e.target.files?.[0] || null)} />
            </label>
            {ep.image_url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} disabled={busy}
                                     onClick={() => run(() => deleteEpisodeImage(ep.id), t('Image retirée.'))}>{t('Retirer l’image')}</button>}
            <label className="field">{t('Transcription')} <span className="field-hint">{t('VTT, SRT, TXT ou JSON (podcast:transcript), 2 Mo au plus.')}</span>
              <input className="input" type="file" accept=".vtt,.srt,.txt,.json" onChange={e => setTranscript(e.target.files?.[0] || null)} />
            </label>
            {ep.transcript_url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} disabled={busy}
                                          onClick={() => run(() => deleteTranscript(ep.id), t('Transcription retirée.'))}>{t('Retirer la transcription')}</button>}
          </div>
        </details>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>{t('Annuler')}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
        </div>
      </form>
    </Sheet>
  )
}

type Listens = PodcastStats['episodes'][number]

function EpisodeRow({ ep, canEdit, listens, onEdit, onChanged }: {
  ep: PodcastEpisode; canEdit: boolean; listens: Listens | undefined; onEdit: () => void; onChanged: (msg: string) => void
}) {
  const [open, setOpen] = useState(false)
  const [err, setErr] = useState('')
  const remove = async () => {
    if (!await confirmDialog({ message: t('Retirer « {title} » du flux ? Les plateformes le retirent à leur prochaine lecture.', { title: ep.title }), confirmLabel: t('Retirer'), danger: true })) return
    try { await deleteEpisode(ep.id); onChanged(t('Épisode retiré du flux.')) } catch (e) { setErr((e as Error).message) }
  }
  const retry = async () => { try { await retryAudio(ep.id); onChanged(t('Préparation du son relancée.')) } catch (e) { setErr((e as Error).message) } }
  const failed = ep.state === 'error' || !!ep.stale
  return (
    <li className="card pod-ep">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: 8, flexWrap: 'nowrap' }}>
        <button type="button" className="col linkbtn" style={{ gap: 4, minWidth: 0, textAlign: 'left' }} aria-expanded={open} onClick={() => setOpen(o => !o)}>
          <span className="strong ellipsis">
            {ep.episode_number ? <span className="muted">{ep.season_number ? `S${ep.season_number} · ` : ''}#{ep.episode_number} </span> : null}{ep.title}
          </span>
          <span className="row tiny muted" style={{ gap: 8 }}>
            <span className={`pod-chip ${STATE_TONE[ep.state]}`}>{t(EPISODE_STATE_LABEL[ep.state])}</span>
            {ep.publish_at && <span><Icon name="clock" size={13} /> {fmtDateTime(ep.publish_at)}</span>}
            {ep.duration_sec ? <span>{formatDuration(ep.duration_sec)}</span> : null}
            {ep.episode_type !== 'full' && <span>{t(EPISODE_TYPE_LABEL[ep.episode_type])}</span>}
            {listens && listens.total > 0 && <span>{listens.total > 1 ? t('{n} écoutes', { n: listens.total }) : t('{n} écoute', { n: listens.total })}</span>}
          </span>
        </button>
        {canEdit && (
          <div className="row-nw" style={{ gap: 4 }}>
            {failed && !fromPost(ep) && <button type="button" className="btn btn-sm" onClick={retry}><Icon name="refresh" size={16} />{t('Relancer')}</button>}
            <button type="button" className="icon-btn btn-sm btn-ghost" aria-label={t('Modifier « {title} »', { title: ep.title })} onClick={onEdit}><Icon name="edit" size={16} /></button>
            <button type="button" className="icon-btn btn-sm btn-ghost" aria-label={t('Retirer « {title} » du flux', { title: ep.title })} onClick={remove}><Icon name="trash" size={16} /></button>
          </div>
        )}
      </div>
      {ep.state === 'error' && ep.audio_error && <Msg kind="err">{ep.audio_error}</Msg>}
      {failed && fromPost(ep) && <p className="tiny muted" style={{ margin: 0 }}>{t('Cet épisode vient d’une publication : relancez-la depuis le planning.')} <Link to="/planning">{t('Voir le planning')}</Link></p>}
      {open && (
        <>
          {ep.audio_state === 'ready' && <audio controls preload="none" src={privateAudioUrl(ep.id)} style={{ width: '100%' }} />}
          <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{ep.description}</p>
          <p className="tiny muted" style={{ margin: 0 }}>
            {[ep.audio_size ? fmtSize(ep.audio_size) : null, listens ? t('{n} écoute(s) ces 7 derniers jours', { n: listens.last_7d }) : null].filter(Boolean).join(' · ')}
          </p>
        </>
      )}
      {err && <Msg kind="err">{err}</Msg>}
    </li>
  )
}

export function PodcastEpisodes({ show, episodes, canEdit, listens, onChanged }: {
  show: PodcastShow; episodes: PodcastEpisode[]; canEdit: boolean; listens: Listens[]; onChanged: () => void
}) {
  const { setAccount } = useSession()
  const nav = useNavigate()
  const [editing, setEditing] = useState<PodcastEpisode | null>(null)
  const [note, setNote] = useState('')
  const done = (msg: string) => { setEditing(null); setNote(msg); onChanged() }
  return (
    <section className="card col acc-panel-card" aria-labelledby="pod-eps">
      <h3 id="pod-eps" className="acc-panel-h">{t('Épisodes ({n})', { n: episodes.length })}</h3>
      {note && <Msg kind="ok">{note}</Msg>}
      {episodes.length === 0 && (
        <p className="small muted" style={{ margin: 0 }}>
          {t('Aucun épisode pour l’instant. Programmez-en un depuis Nouvelle publication : choisissez une vidéo ou un son, puis cochez {show}.', { show: show.title })}
        </p>
      )}
      {episodes.length > 0 && (
        <ul className="col" style={{ gap: 10, listStyle: 'none', padding: 0, margin: 0 }}>
          {episodes.map(ep => (
            <EpisodeRow key={ep.id} ep={ep} canEdit={canEdit} listens={listens.find(l => l.id === ep.id)} onEdit={() => setEditing(ep)} onChanged={done} />
          ))}
        </ul>
      )}
      {canEdit && (
        <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => { setAccount(`podcast:${show.id}`); nav('/nouvelle') }}>
          <Icon name="plus" size={16} />{t('Nouvelle publication')}
        </button>
      )}
      {editing && <EditSheet ep={editing} onClose={() => setEditing(null)} onDone={done} />}
    </section>
  )
}
