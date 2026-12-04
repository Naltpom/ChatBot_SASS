// Écran « Podcasts » (user story 57) : une émission = un flux RSS servi par cm (https://cm.chapote.fr/podcast/<slug>.xml),
// inscrit une fois à la main sur Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube Music et Podcast Index.
// - /podcasts : mes émissions, « Nouvelle émission » ;
// - /podcasts/:id : l'émission (adresse du flux à copier, ce qui manque pour l'inscription), ses épisodes (depuis un
//   fichier son ou une vidéo de la bibliothèque, programmés comme une publication), « Inscrire mon podcast »
//   (lien et étapes par plateforme, adresse de l'émission une fois acceptée), aperçu du flux.
// Règles et libellés communs : core/podcast.ts ; appels : api/podcasts.ts. Le planning n'en sait rien : il montre les
// épisodes comme des cartes génériques (GET /calendar → extras).
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { getAssetsPage, type Asset } from '../../api'
import {
  createEpisode, createShow, deleteEpisode, deleteEpisodeImage, deleteShow, deleteTranscript, getFeedPreview, getShow,
  getShows, privateAudioUrl, putEpisodeImage, putShowImage, putTranscript, retryAudio, updateEpisode, updateShow,
  uploadEpisodeFile, type EpisodeInput, type FeedPreview, type ShowInput,
} from '../../api/podcasts'
import { confirmDialog } from '../../components/confirm'
import { Empty, Icon, Msg, Sheet, Skeleton } from '../../components/ui'
import {
  APPLE_CATEGORIES, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, EPISODE_TYPES,
  SHOW_PROBLEM_TEXT, SHOW_TYPE_LABEL, SHOW_TYPES, TRANSCRIPT_FORMATS, audioFileKind, categoryLabel, episodeProblems,
  formatDuration, imageSideOk, listingUrlOk, showProblems, slugify,
  type Category, type DirectoryId, type EpisodeState, type EpisodeType, type PodcastEpisode, type PodcastShow, type ShowType,
} from '../../core/podcast.ts'
import { fmtDateTime, fmtSize, toLocalInput } from '../../format'
import { getLang, t } from '../../i18n'
import { useLoad, useRole, useSession } from '../../session'
import './podcasts.css'

const STATE_TONE: Record<EpisodeState, string> = {
  published: 'pod-ok', scheduled: 'pod-info', draft: 'pod-muted', receiving: 'pod-info', processing: 'pod-info',
  error: 'pod-err', deleted: 'pod-muted',
}

function StateChip({ s }: { s: EpisodeState }) {
  return <span className={`pod-chip ${STATE_TONE[s]}`}>{t(EPISODE_STATE_LABEL[s])}</span>
}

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

/** Côté réel d'une image choisie (contrôle avant l'envoi : carré de 1 400 à 3 000 px). */
function imageSide(file: File): Promise<{ w: number; h: number }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => { resolve({ w: img.naturalWidth, h: img.naturalHeight }); URL.revokeObjectURL(url) }
    img.onerror = () => { reject(new Error(t('Image illisible : JPEG ou PNG.'))); URL.revokeObjectURL(url) }
    img.src = url
  })
}

// --------------------------------------------------------------------------
// Émission : création et modification
// --------------------------------------------------------------------------

const LANGS: [string, string][] = [['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien'], ['pt', 'Portugais']]

function CategoryPicker({ value, onChange }: { value: Category[]; onChange: (v: Category[]) => void }) {
  const lang = getLang()
  const rows = value.length ? value : [['', null] as unknown as Category]
  const set = (i: number, c: Category | null) => {
    const next = [...rows]
    if (c) next[i] = c; else next.splice(i, 1)
    onChange(next.filter(x => x[0]))
  }
  return (
    <fieldset className="pod-cats">
      <legend className="field">{t('Catégories Apple Podcasts (1 à 3)')}</legend>
      {rows.map((c, i) => (
        <div key={i} className="row" style={{ gap: 8 }}>
          <select className="input" aria-label={t('Catégorie {n}', { n: i + 1 })} value={c[0]} onChange={e => set(i, e.target.value ? [e.target.value, null] : null)}>
            <option value="">{t('Choisir…')}</option>
            {Object.keys(APPLE_CATEGORIES).map(m => <option key={m} value={m}>{categoryLabel([m, null], lang)}</option>)}
          </select>
          {c[0] && APPLE_CATEGORIES[c[0]]?.length > 0 && (
            <select className="input" aria-label={t('Sous-catégorie {n}', { n: i + 1 })} value={c[1] || ''} onChange={e => set(i, [c[0], e.target.value || null])}>
              <option value="">{t('(sans sous-catégorie)')}</option>
              {APPLE_CATEGORIES[c[0]].map(s => <option key={s} value={s}>{categoryLabel([c[0], s], lang).split(' › ')[1]}</option>)}
            </select>
          )}
          {value.length > 0 && <button type="button" className="icon-btn btn-sm btn-ghost" aria-label={t('Retirer')} onClick={() => set(i, null)}><Icon name="close" size={16} /></button>}
        </div>
      ))}
      {value.length > 0 && value.length < 3 && (
        <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => onChange([...value, ['', null] as unknown as Category])}>
          <Icon name="plus" size={16} />{t('Ajouter une catégorie')}
        </button>
      )}
    </fieldset>
  )
}

function ShowSheet({ show, onClose, onDone }: { show: PodcastShow | null; onClose: () => void; onDone: (s: PodcastShow) => void }) {
  const { org } = useSession()
  const [f, setF] = useState<Required<Pick<ShowInput, 'title' | 'description' | 'author' | 'owner_email' | 'language'>> & ShowInput>(() => ({
    title: show?.title || '', subtitle: show?.subtitle || '', description: show?.description || '', author: show?.author || '',
    owner_name: show?.owner_name || '', owner_email: show?.owner_email || '', language: show?.language || 'fr',
    categories: show?.categories || [], explicit: show?.explicit || false, show_type: show?.show_type || 'episodic',
    website: show?.website || '', copyright: show?.copyright || '', locked: show ? show.locked : true, slug: show?.slug || '',
  }))
  const [slugTouched, setSlugTouched] = useState(!!show)
  const [image, setImage] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF(x => ({
    ...x, [k]: v, ...(k === 'title' && !slugTouched ? { slug: slugify(String(v)) } : {}),
  }))
  const slugLocked = !!show && (show.published || 0) > 0
  const problems = showProblems({ ...f, categories: (f.categories || []).filter(c => c[0]), slug: f.slug || '' })
  const pickImage = async (file: File | null) => {
    setErr('')
    if (!file) { setImage(null); return }
    try {
      const { w, h } = await imageSide(file)
      if (!imageSideOk(w, h)) { setErr(t('Image : carré de 1 400 à 3 000 px (celle-ci fait {w} × {h}).', { w, h })); return }
      setImage(file)
    } catch (e) { setErr((e as Error).message) }
  }
  const save = async () => {
    if (problems.length) { setErr(t(SHOW_PROBLEM_TEXT[problems[0]])); return }
    if (!show && !image) { setErr(t('Ajoutez l’image de l’émission : Apple et Spotify la demandent.')); return }
    setBusy(true); setErr('')
    try {
      const body: ShowInput = { ...f, categories: (f.categories || []).filter(c => c[0]) }
      if (slugLocked || (show && body.slug === show.slug)) delete body.slug
      let saved = show ? await updateShow(show.id, body) : await createShow({ ...body, org_id: org })
      if (image) saved = await putShowImage(saved.id, image)
      onDone(saved)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={show ? t('Modifier l’émission') : t('Nouvelle émission')} onClose={onClose} className="pod-sheet">
      <form className="col" style={{ gap: 14 }} onSubmit={e => { e.preventDefault(); save() }}>
        <label className="field">{t('Titre')}
          <input className="input" required maxLength={255} value={f.title} onChange={e => set('title', e.target.value)} />
        </label>
        <label className="field">{t('Sous-titre')} <span className="field-hint">{t('Facultatif : une phrase sous le titre.')}</span>
          <input className="input" maxLength={255} value={f.subtitle || ''} onChange={e => set('subtitle', e.target.value)} />
        </label>
        <label className="field">{t('Description')}
          <textarea className="input" required rows={4} maxLength={4000} value={f.description} onChange={e => set('description', e.target.value)} />
        </label>
        <div className="pod-grid2">
          <label className="field">{t('Auteur')}
            <input className="input" required maxLength={255} value={f.author} onChange={e => set('author', e.target.value)} />
          </label>
          <label className="field">{t('Langue')}
            <select className="input" value={f.language} onChange={e => set('language', e.target.value)}>
              {LANGS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
            </select>
          </label>
        </div>
        <div className="pod-grid2">
          <label className="field">{t('E-mail du propriétaire')}
            <span className="field-hint">{t('Une adresse dédiée à l’émission (ex. podcast@votre-domaine.fr), jamais une adresse personnelle : elle est publique dans le flux et reçoit les codes de vérification.')}</span>
            <input className="input" type="email" required placeholder="podcast@…" value={f.owner_email} onChange={e => set('owner_email', e.target.value)} />
          </label>
          <label className="field">{t('Nom du propriétaire')} <span className="field-hint">{t('Facultatif (sinon l’auteur).')}</span>
            <input className="input" maxLength={255} value={f.owner_name || ''} onChange={e => set('owner_name', e.target.value)} />
          </label>
        </div>
        <CategoryPicker value={f.categories || []} onChange={v => set('categories', v)} />
        <label className="field">{t('Type d’émission')}
          <select className="input" value={f.show_type} onChange={e => set('show_type', e.target.value as ShowType)}>
            {SHOW_TYPES.map(s => <option key={s} value={s}>{t(SHOW_TYPE_LABEL[s])}</option>)}
          </select>
        </label>
        <label className="field">{t('Image de l’émission')}
          <span className="field-hint">{t('Carré de 1 400 à 3 000 px, JPEG ou PNG (une image transparente est posée sur du blanc).')}</span>
          {show?.image_url && !image && <img className="pod-cover-sm" src={show.image_url} alt="" />}
          <input className="input" type="file" accept="image/jpeg,image/png" onChange={e => pickImage(e.target.files?.[0] || null)} />
        </label>
        <label className="field">{t('Adresse du flux')}
          <span className="field-hint">{slugLocked ? t('Fixée depuis la première publication : les plateformes suivent cette adresse.') : t('Lettres minuscules, chiffres et tirets. Ne la changez plus une fois le podcast inscrit.')}</span>
          <div className="pod-slug"><span className="muted">/podcast/</span>
            <input className="input" required disabled={slugLocked} value={f.slug} onChange={e => { setSlugTouched(true); set('slug', e.target.value.toLowerCase()) }} />
            <span className="muted">.xml</span></div>
        </label>
        <div className="pod-grid2">
          <label className="field">{t('Site')} <span className="field-hint">{t('Facultatif.')}</span>
            <input className="input" type="url" placeholder="https://" value={f.website || ''} onChange={e => set('website', e.target.value)} />
          </label>
          <label className="field">{t('Droits')} <span className="field-hint">{t('Facultatif (ex. © 2026 Chapote).')}</span>
            <input className="input" maxLength={255} value={f.copyright || ''} onChange={e => set('copyright', e.target.value)} />
          </label>
        </div>
        <label className="row small" style={{ gap: 8 }}>
          <input type="checkbox" checked={!!f.explicit} onChange={e => set('explicit', e.target.checked)} />{t('Contenu explicite (langage ou sujets pour adultes)')}
        </label>
        <label className="row small" style={{ gap: 8 }}>
          <input type="checkbox" checked={!!f.locked} onChange={e => set('locked', e.target.checked)} />
          {t('Verrouiller le flux (podcast:locked) : personne d’autre ne peut l’importer chez un autre hébergeur.')}
        </label>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn btn-ghost" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : show ? t('Enregistrer') : t('Créer l’émission')}</button>
        </div>
      </form>
    </Sheet>
  )
}

// --------------------------------------------------------------------------
// Épisode : ajout (fichier ou vidéo) et modification
// --------------------------------------------------------------------------

type When = 'now' | 'later' | 'draft'

function EpisodeSheet({ show, ep, onClose, onDone }: { show: PodcastShow; ep: PodcastEpisode | null; onClose: () => void; onDone: (msg: string) => void }) {
  const next = ((show.episodes || []).reduce((m, e) => Math.max(m, e.episode_number || 0), 0) || 0) + 1
  const [title, setTitle] = useState(ep?.title || '')
  const [description, setDescription] = useState(ep?.description || '')
  const [number, setNumber] = useState<string>(ep ? String(ep.episode_number ?? '') : show.show_type === 'serial' ? String(next) : '')
  const [season, setSeason] = useState<string>(ep?.season_number ? String(ep.season_number) : '')
  const [type, setType] = useState<EpisodeType>(ep?.episode_type || 'full')
  const [when, setWhen] = useState<When>(ep ? (ep.publish_at ? 'later' : 'draft') : 'later')
  const [at, setAt] = useState(toLocalInput(ep?.publish_at ? new Date(ep.publish_at) : new Date(Date.now() + 3600_000)))
  const [source, setSource] = useState<'file' | 'asset'>('file')
  const [file, setFile] = useState<File | null>(null)
  const [assetId, setAssetId] = useState<number | null>(null)
  const [image, setImage] = useState<File | null>(null)
  const [transcript, setTranscript] = useState<File | null>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const { org } = useSession()
  const assets = useLoad(() => (ep ? Promise.resolve(null) : getAssetsPage(org, { limit: 50, sort: 'date', order: 'desc' })), [org, !!ep])
  const toNum = (s: string) => (s.trim() ? Number(s) : null)

  const save = async () => {
    const problems = episodeProblems({ title, description, episode_number: toNum(number), season_number: toNum(season), episode_type: type })
    if (problems.length) { setErr(t(EPISODE_PROBLEM_TEXT[problems[0]])); return }
    if (!ep && source === 'file' && !file) { setErr(t('Choisissez le fichier son (MP3 ou M4A) ou une vidéo.')); return }
    if (!ep && source === 'asset' && !assetId) { setErr(t('Choisissez une vidéo de la bibliothèque.')); return }
    if (file && !audioFileKind(file)) { setErr(t('Fichier non pris en charge : MP3, M4A, MP4 ou MOV.')); return }
    if (image) {
      const { w, h } = await imageSide(image).catch(() => ({ w: 0, h: 0 }))
      if (!imageSideOk(w, h)) { setErr(t('Image : carré de 1 400 à 3 000 px (celle-ci fait {w} × {h}).', { w, h })); return }
    }
    setBusy(true); setErr('')
    try {
      const body: EpisodeInput = {
        title, description, episode_number: toNum(number), season_number: toNum(season), episode_type: type,
        ...(when === 'now' ? { publish_now: true } : { publish_at: when === 'later' ? new Date(at).toISOString() : null }),
      }
      let saved: PodcastEpisode
      if (ep) saved = await updateEpisode(ep.id, body)
      else {
        body.source = source === 'file' ? { kind: 'upload', file_name: file!.name, size: file!.size } : { kind: 'asset', id: assetId! }
        saved = await createEpisode(show.id, body)
        if (source === 'file') { setProgress(0); saved = await uploadEpisodeFile(saved, file!, setProgress) }
      }
      if (image) await putEpisodeImage(saved.id, image)
      if (transcript) {
        const ext = (/\.([a-z0-9]+)$/i.exec(transcript.name)?.[1] || 'txt').toLowerCase()
        await putTranscript(saved.id, transcript, TRANSCRIPT_FORMATS.includes(ext) ? ext : 'txt')
      }
      onDone(ep ? t('Épisode enregistré.') : t('Épisode ajouté : le son est en préparation, il entre dans le flux à son heure dès qu’il est prêt.'))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false); setProgress(null) }
  }

  return (
    <Sheet title={ep ? t('Modifier l’épisode') : t('Nouvel épisode')} onClose={onClose} className="pod-sheet">
      <form className="col" style={{ gap: 14 }} onSubmit={e => { e.preventDefault(); save() }}>
        {!ep && (
          <fieldset className="col" style={{ gap: 8 }}>
            <legend className="field">{t('Son de l’épisode')}</legend>
            <div className="seg" role="group" aria-label={t('Source du son')}>
              <button type="button" aria-pressed={source === 'file'} onClick={() => setSource('file')}>{t('Fichier')}</button>
              <button type="button" aria-pressed={source === 'asset'} onClick={() => setSource('asset')}>{t('Vidéo de la bibliothèque')}</button>
            </div>
            {source === 'file' ? (
              <label className="field"><span className="field-hint">{t('MP3 ou M4A gardés tels quels ; d’une vidéo (MP4, MOV), cm extrait le son en MP3 128 kb/s, volume harmonisé (−16 LUFS).')}</span>
                <input className="input" type="file" accept="audio/mpeg,audio/mp4,audio/x-m4a,.mp3,.m4a,video/mp4,video/quicktime" onChange={e => setFile(e.target.files?.[0] || null)} />
                {file && <span className="tiny muted">{file.name} · {fmtSize(file.size)}</span>}
              </label>
            ) : (
              <label className="field"><span className="field-hint">{t('cm extrait le son de la vidéo (MP3 128 kb/s, −16 LUFS).')}</span>
                <select className="input" value={assetId ?? ''} onChange={e => setAssetId(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">{assets.loading ? t('Chargement…') : t('Choisir une vidéo…')}</option>
                  {(assets.data?.items || []).filter((a: Asset) => !a.removed).map((a: Asset) => <option key={a.id} value={a.id}>{a.title || a.name}</option>)}
                </select>
              </label>
            )}
          </fieldset>
        )}
        <label className="field">{t('Titre')}
          <input className="input" required maxLength={255} value={title} onChange={e => setTitle(e.target.value)} />
        </label>
        <label className="field">{t('Description')}
          <textarea className="input" required rows={4} maxLength={4000} value={description} onChange={e => setDescription(e.target.value)} />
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
        <fieldset className="col" style={{ gap: 8 }}>
          <legend className="field">{t('Publication')}</legend>
          <div className="seg" role="group" aria-label={t('Publication')}>
            <button type="button" aria-pressed={when === 'later'} onClick={() => setWhen('later')}>{t('Programmer')}</button>
            <button type="button" aria-pressed={when === 'now'} onClick={() => setWhen('now')}>{t('Tout de suite')}</button>
            <button type="button" aria-pressed={when === 'draft'} onClick={() => setWhen('draft')}>{t('Brouillon')}</button>
          </div>
          {when === 'later' && <input className="input" type="datetime-local" aria-label={t('Date et heure')} required value={at} onChange={e => setAt(e.target.value)} />}
          <span className="field-hint">{t('L’épisode entre dans le flux à cette heure ; les plateformes le relèvent ensuite (de quelques minutes à quelques heures).')}</span>
        </fieldset>
        <details>
          <summary className="small">{t('Image et transcription (facultatives)')}</summary>
          <div className="col" style={{ gap: 10, marginTop: 10 }}>
            <label className="field">{t('Image de l’épisode')} <span className="field-hint">{t('Carré de 1 400 à 3 000 px ; sinon celle de l’émission.')}</span>
              <input className="input" type="file" accept="image/jpeg,image/png" onChange={e => setImage(e.target.files?.[0] || null)} />
            </label>
            {ep?.image_url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={async () => { await deleteEpisodeImage(ep.id); onDone(t('Image retirée.')) }}>{t('Retirer l’image')}</button>}
            <label className="field">{t('Transcription')} <span className="field-hint">{t('VTT, SRT, TXT ou JSON (podcast:transcript), 2 Mo au plus.')}</span>
              <input className="input" type="file" accept=".vtt,.srt,.txt,.json" onChange={e => setTranscript(e.target.files?.[0] || null)} />
            </label>
            {ep?.transcript_url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={async () => { await deleteTranscript(ep.id); onDone(t('Transcription retirée.')) }}>{t('Retirer la transcription')}</button>}
          </div>
        </details>
        {progress !== null && <div className="pod-progress" role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${Math.round(progress * 100)}%` }} /></div>}
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>{t('Annuler')}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? (progress !== null ? t('Envoi… {n} %', { n: Math.round(progress * 100) }) : t('Enregistrement…')) : ep ? t('Enregistrer') : t('Ajouter l’épisode')}</button>
        </div>
      </form>
    </Sheet>
  )
}

// --------------------------------------------------------------------------
// Inscrire mon podcast, aperçu du flux
// --------------------------------------------------------------------------

function DirectoriesSheet({ show, canEdit, onClose, onSaved }: { show: PodcastShow; canEdit: boolean; onClose: () => void; onSaved: (s: PodcastShow) => void }) {
  const [urls, setUrls] = useState<Partial<Record<DirectoryId, string>>>(show.listings || {})
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState<DirectoryId | null>(null)
  const save = async (id: DirectoryId) => {
    const url = (urls[id] || '').trim()
    if (url && !listingUrlOk(url)) { setErr(t('Adresse de l’émission : https:// obligatoire.')); return }
    setErr('')
    try { const s = await updateShow(show.id, { listings: { [id]: url || null } }); onSaved(s); setSaved(id) }
    catch (e) { setErr((e as Error).message) }
  }
  return (
    <Sheet title={t('Inscrire mon podcast')} onClose={onClose} className="pod-sheet">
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
            {canEdit && (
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

// --------------------------------------------------------------------------
// Pages
// --------------------------------------------------------------------------

function Cover({ url, size = 72 }: { url: string | null; size?: number }) {
  return url ? <img className="pod-cover" src={url} alt="" width={size} height={size} loading="lazy" />
    : <span className="pod-cover pod-cover-empty" style={{ width: size, height: size }} aria-hidden="true"><Icon name="mic" size={size / 3} /></span>
}

function EpisodeRow({ ep, open, canEdit, onEdit, onChanged }: { ep: PodcastEpisode; open: boolean; canEdit: boolean; onEdit: () => void; onChanged: (msg: string) => void }) {
  const [err, setErr] = useState('')
  const remove = async () => {
    if (!await confirmDialog({ message: t('Retirer « {title} » du flux ? Les plateformes le retirent à leur prochaine lecture.', { title: ep.title }), confirmLabel: t('Retirer'), danger: true })) return
    try { await deleteEpisode(ep.id); onChanged(t('Épisode retiré du flux.')) } catch (e) { setErr((e as Error).message) }
  }
  const retry = async () => { try { await retryAudio(ep.id); onChanged(t('Préparation du son relancée.')) } catch (e) { setErr((e as Error).message) } }
  return (
    <li className={`card pod-ep${open ? ' pod-ep-open' : ''}`} id={`episode-${ep.id}`}>
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
        <div className="col" style={{ gap: 4, minWidth: 0 }}>
          <h3 className="ellipsis" style={{ margin: 0, fontSize: 15.5 }}>
            {ep.episode_number ? <span className="muted">{ep.season_number ? `S${ep.season_number} · ` : ''}#{ep.episode_number} </span> : null}{ep.title}
          </h3>
          <div className="row tiny muted" style={{ gap: 8 }}>
            <StateChip s={ep.state} />
            {ep.publish_at && <span><Icon name="clock" size={13} /> {fmtDateTime(ep.publish_at)}</span>}
            {ep.duration_sec ? <span>{formatDuration(ep.duration_sec)}</span> : null}
            {ep.audio_size ? <span>{fmtSize(ep.audio_size)}</span> : null}
            {ep.episode_type !== 'full' && <span>{t(EPISODE_TYPE_LABEL[ep.episode_type])}</span>}
            {ep.ref && <span title={t('Référence de la routine')}>{ep.ref}</span>}
          </div>
        </div>
        {canEdit && (
          <div className="row" style={{ gap: 4 }}>
            {(ep.state === 'error' || ep.stale) && <button type="button" className="btn btn-sm" onClick={retry}><Icon name="refresh" size={16} />{t('Relancer')}</button>}
            <button type="button" className="icon-btn btn-sm btn-ghost" aria-label={t('Modifier')} onClick={onEdit}><Icon name="edit" size={16} /></button>
            <button type="button" className="icon-btn btn-sm btn-ghost" aria-label={t('Retirer')} onClick={remove}><Icon name="trash" size={16} /></button>
          </div>
        )}
      </div>
      {ep.state === 'error' && ep.audio_error && <Msg kind="err">{ep.audio_error}</Msg>}
      {open && ep.audio_state === 'ready' && <audio controls preload="none" src={privateAudioUrl(ep.id)} style={{ width: '100%' }} />}
      {open && <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{ep.description}</p>}
      {err && <Msg kind="err">{err}</Msg>}
    </li>
  )
}

function ShowPage({ id }: { id: number }) {
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const openId = Number(params.get('episode')) || null
  const data = useLoad(() => getShow(id), [id])
  const [sheet, setSheet] = useState<null | 'edit' | 'add' | 'dirs' | 'feed' | { ep: PodcastEpisode }>(null)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const show = data.data
  const canEdit = !!show?.can_edit
  const busy = useMemo(() => (show?.episodes || []).some(e => e.state === 'processing' || e.state === 'receiving'), [show])
  useEffect(() => {   // son en préparation : relit l'émission toutes les 5 s
    if (!busy) return
    const h = window.setInterval(() => data.reload(), 5000)
    return () => window.clearInterval(h)
  }, [busy]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (openId && show) document.getElementById(`episode-${openId}`)?.scrollIntoView({ block: 'center' })
  }, [openId, !!show]) // eslint-disable-line react-hooks/exhaustive-deps
  const done = (msg: string) => { setSheet(null); setNote(msg); data.reload() }
  const remove = async () => {
    if (!show || !await confirmDialog({ message: t('Supprimer « {title} », son flux et tous ses épisodes ? Les plateformes ne trouveront plus le flux.', { title: show.title }), confirmLabel: t('Supprimer'), danger: true })) return
    try { await deleteShow(show.id); nav('/podcasts', { state: { flash: t('Émission supprimée.') } }) } catch (e) { setErr((e as Error).message) }
  }
  if (data.error) return <Msg kind="err">{data.error}</Msg>
  if (!show) return <Skeleton h={160} n={2} />
  const listed = DIRECTORIES.filter(d => show.listings?.[d.id])
  return (
    <>
      <div className="page-head">
        <div className="row" style={{ gap: 14, alignItems: 'center', flexWrap: 'nowrap', minWidth: 0 }}>
          <Cover url={show.image_url} />
          <div style={{ minWidth: 0 }}>
            <Link to="/podcasts" className="tiny muted"><Icon name="left" size={13} />{t('Podcasts')}</Link>
            <h1 className="ellipsis" style={{ margin: 0 }}>{show.title}</h1>
            <p className="small muted" style={{ margin: 0 }}>{show.author} · {show.categories.map(c => categoryLabel(c, getLang())).join(', ')}</p>
          </div>
        </div>
        {canEdit && <button type="button" className="btn btn-primary btn-sm" onClick={() => setSheet('add')}><Icon name="plus" size={16} />{t('Nouvel épisode')}</button>}
      </div>
      {note && <Msg kind="ok">{note}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <section className="card col" style={{ gap: 10 }}>
        <CopyFeed url={show.feed_url} />
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn btn-sm" onClick={() => setSheet('dirs')}><Icon name="share" size={16} />{t('Inscrire mon podcast')}</button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSheet('feed')}><Icon name="eye" size={16} />{t('Aperçu du flux')}</button>
          <Link className="btn btn-sm btn-ghost" to="/stats/podcasts"><Icon name="chart" size={16} />{t('Écoutes')}</Link>
          {canEdit && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSheet('edit')}><Icon name="edit" size={16} />{t('Modifier')}</button>}
          {canEdit && <button type="button" className="btn btn-sm btn-ghost" style={{ color: 'var(--danger)' }} onClick={remove}><Icon name="trash" size={16} />{t('Supprimer')}</button>}
        </div>
        {listed.length > 0 && (
          <div className="row tiny" style={{ gap: 6 }}>
            <span className="muted">{t('Sur :')}</span>
            {listed.map(d => <a key={d.id} className="ptag" href={show.listings[d.id]} target="_blank" rel="noreferrer">{d.name}</a>)}
          </div>
        )}
        {!show.image_url && <Msg kind="info">{t('Ajoutez l’image de l’émission (Modifier) : Apple et Spotify la demandent.')}</Msg>}
      </section>
      <section className="col" style={{ gap: 10 }} aria-labelledby="pod-eps">
        <h2 id="pod-eps" className="section-title">{t('Épisodes ({n})', { n: show.episodes?.length || 0 })}</h2>
        {(show.episodes || []).length === 0 && (
          <Empty title={t('Aucun épisode')} icon="mic">
            <p style={{ margin: 0 }}>{t('Ajoutez un fichier son, ou le son d’une vidéo de la bibliothèque, et choisissez son heure de sortie.')}</p>
          </Empty>
        )}
        <ul className="col pod-eps" style={{ gap: 10, listStyle: 'none', padding: 0, margin: 0 }}>
          {(show.episodes || []).map(ep => (
            <EpisodeRow key={ep.id} ep={ep} canEdit={canEdit} open={openId === ep.id}
                        onEdit={() => setSheet({ ep })} onChanged={m => { setNote(m); data.reload() }} />
          ))}
        </ul>
        {openId && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => setParams({})}>{t('Tout replier')}</button>}
      </section>
      {sheet === 'edit' && <ShowSheet show={show} onClose={() => setSheet(null)} onDone={() => done(t('Émission enregistrée.'))} />}
      {sheet === 'add' && <EpisodeSheet show={show} ep={null} onClose={() => setSheet(null)} onDone={done} />}
      {sheet && typeof sheet === 'object' && <EpisodeSheet show={show} ep={sheet.ep} onClose={() => setSheet(null)} onDone={done} />}
      {sheet === 'dirs' && <DirectoriesSheet show={show} canEdit={canEdit} onClose={() => setSheet(null)} onSaved={() => data.reload()} />}
      {sheet === 'feed' && <FeedSheet id={show.id} onClose={() => setSheet(null)} />}
    </>
  )
}

function ShowList() {
  const nav = useNavigate()
  const { org } = useSession()
  const { canEdit } = useRole()
  const shows = useLoad(() => getShows(org), [org])
  const [creating, setCreating] = useState(false)
  const flash = (useLocation().state as { flash?: string } | null)?.flash
  let body: ReactNode
  if (shows.error) body = <Msg kind="err">{shows.error}</Msg>
  else if (!shows.data) body = <Skeleton h={110} n={2} />
  else if (!shows.data.length) body = (
    <Empty title={t('Aucun podcast')} icon="mic">
      <p style={{ margin: '0 0 14px' }}>{t('Créez une émission : cm sert son flux RSS, que vous inscrivez une fois sur Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music. Chaque épisode programmé y paraît à son heure.')}</p>
      {canEdit && <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}><Icon name="plus" size={16} />{t('Nouvelle émission')}</button>}
    </Empty>
  )
  else body = (
    <ul className="col" style={{ gap: 12, listStyle: 'none', padding: 0, margin: 0 }}>
      {shows.data.map(s => (
        <li key={s.id} className="card pod-show">
          <Link to={`/podcasts/${s.id}`} className="row" style={{ gap: 14, flexWrap: 'nowrap', color: 'inherit', textDecoration: 'none', minWidth: 0 }}>
            <Cover url={s.image_url} />
            <div className="col" style={{ gap: 4, minWidth: 0 }}>
              <h2 className="ellipsis" style={{ margin: 0, fontSize: 17 }}>{s.title}</h2>
              <span className="small muted">{t('{p} publié(s) · {s} programmé(s)', { p: s.published || 0, s: s.scheduled || 0 })}</span>
              <div className="row tiny" style={{ gap: 4 }}>
                {DIRECTORIES.filter(d => s.listings?.[d.id]).map(d => <span key={d.id} className="ptag">{d.name}</span>)}
              </div>
            </div>
          </Link>
          <CopyFeed url={s.feed_url} />
        </li>
      ))}
    </ul>
  )
  return (
    <>
      <div className="page-head">
        <div><h1>{t('Podcasts')}</h1><p>{t('Un flux RSS par émission, pour Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music.')}</p></div>
        {canEdit && shows.data && shows.data.length > 0 && <button type="button" className="btn btn-sm" onClick={() => setCreating(true)}><Icon name="plus" size={16} />{t('Nouvelle émission')}</button>}
      </div>
      {flash && <Msg kind="ok">{flash}</Msg>}
      {body}
      {creating && <ShowSheet show={null} onClose={() => setCreating(false)} onDone={s => { setCreating(false); nav(`/podcasts/${s.id}`) }} />}
    </>
  )
}

export default function Podcasts() {
  const { id } = useParams()
  return id ? <ShowPage key={id} id={Number(id)} /> : <ShowList />
}
