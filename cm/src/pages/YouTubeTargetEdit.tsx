// Planning, carte d'une cible YouTube : format (Short ou vidéo), avancement de l'envoi, lien de YouTube Studio,
// sous-titres, playlists et premier commentaire avec leur état, miniature d'une vidéo longue, remplacement de la vidéo
// avant la sortie, « Dépublier » après ; « Modifier » ouvre format, textes, visibilité et options de Studio (PATCH /targets/{id}), avec les champs que
// YouTube ne laisse plus changer figés.
// Décisions : youtube-target-logic.ts ; règles communes : core/youtube.ts.
import { useState } from 'react'
import { deleteCaptions, patchTarget, putCaptions, putCover, reuploadVideo, type CalendarItem, type Post, type Target } from '../api'
import {
  formatChoices, fromApi, onlineEditable, visibilityChoices, YT_DESCRIPTION_MAX_BYTES, YT_NOTIFY_FROZEN_HINT, YT_TITLE_MAX, YT_UPLOAD_STEP_TEXT,
  type YouTubeCaptionRow, type YouTubeItemStatus, type YouTubeUploadStatuses, type YouTubeVisibility,
} from '../core/youtube.ts'
import { Icon, Msg } from '../components/ui'
import { confirmDialog, type ConfirmOptions } from '../components/confirm'
import { askRotation, depositError } from '../components/Storage'
import { OwnText } from '../composer/parts'
import { FormatField } from '../composer/youtube'
import { YouTubeStudioFields } from '../composer/YouTubeStudioFields'
import { captionsProblems, isLongUpload, type YouTubeOpts } from '../composer/youtube-options'
import { fmtDateTime, toLocalInput } from '../format'
import { t } from '../i18n'
import { useSession } from '../session'
import { ApplyOthers, useApplyOthers } from './ApplyOthers'
import { editProblems, frozenOpts, initialOpts, targetActions, targetPatch, targetState, withoutFrozen } from './youtube-target-logic'

type TargetItem = Extract<CalendarItem, { kind: 'target' }>
type Act = (fn: () => Promise<unknown>, ask?: ConfirmOptions) => Promise<void>

const VIDEO_ACCEPT = 'video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm'
const COVER_ACCEPT = 'image/jpeg,image/png'

interface Props {
  item: TargetItem; post: Post | null | undefined
  /** Texte commun de la publication (description par défaut). */
  common: string
  editing: boolean; onEditing: (on: boolean) => void; onChanged: () => void
  /** Lignes du report sur les autres plateformes, après l'enregistrement. */
  onApplied: (lines: string[]) => void
}

export function YouTubeTargetEdit({ item, post, common, editing, onEditing, onChanged, onApplied }: Props) {
  if (editing) return <TargetForm item={item} common={common} duration={post?.duration_sec} targets={post?.targets} onDone={lines => { onEditing(false); onApplied(lines); onChanged() }} onCancel={() => onEditing(false)} />
  return <TargetPanel item={item} post={post} onEdit={() => onEditing(true)} onChanged={onChanged} />
}

function TargetPanel({ item, post, onEdit, onChanged }: { item: TargetItem; post: Post | null | undefined; onEdit: () => void; onChanged: () => void }) {
  const { config } = useSession()
  const s = targetState(item)
  const long = isLongUpload({ duration: post?.duration_sec, config, format: fromApi(item.options).format })
  const can = targetActions(item, { config, postTargets: post?.targets ?? null, long })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [progress, setProgress] = useState<number | null>(null)
  const act: Act = async (fn, ask) => {
    if (ask && !await confirmDialog(ask)) return
    setErr(''); setBusy(true)
    try { await fn(); onChanged() } catch (e) { setErr(depositError(e)) } finally { setBusy(false); setProgress(null) }
  }
  const replace = (f: File) => act(() => { setProgress(0); return reuploadVideo(item.post_id, f, askRotation, setProgress, { replace: true }) },
    { message: t('Remplacer la vidéo de cette publication ? Le nouveau fichier part sur chacune de ses plateformes, à la même heure et avec les mêmes textes.'), confirmLabel: t('Remplacer la vidéo') })
  const unpublish = () => act(() => patchTarget(item.id, { options: { privacy_status: 'private' } }),
    { message: t('Rendre la vidéo privée sur YouTube ? Elle reste sur la chaîne, visible de vous seul ; changez sa visibilité pour la republier.'), confirmLabel: t('Dépublier'), danger: true })
  const buttons = can.editOnline || can.cover || can.replace || can.unpublish
  const pct = progress == null ? null : Math.round(progress * 100)
  const { playlists, firstComment } = s.statuses
  if (!post && !s.step && !s.studio && !can.captions && !buttons && !playlists.length && !firstComment) return null
  return (
    <div className="col" style={{ gap: 8 }}>
      {post && <p className="small muted" style={{ margin: 0 }}>{t('Format : {format}', { format: long ? t('Vidéo') : t('Short') })}</p>}
      {s.step && <p className="small strong" role="status" style={{ margin: 0 }}>{t(YT_UPLOAD_STEP_TEXT[s.step], { date: fmtDateTime(s.upload?.publish_at || item.scheduled_at) })}</p>}
      {s.upload?.age_restricted && <p className="small muted" style={{ margin: 0 }}>{t('Restriction d’âge posée dans YouTube Studio.')}</p>}
      {s.studio && <a className="linkbtn" href={s.studio} target="_blank" rel="noreferrer">{t('Ouvrir dans YouTube Studio')} <Icon name="external" size={14} /></a>}
      {can.captions && <Captions targetId={item.id} captions={s.statuses.captions} busy={busy} act={act} />}
      <PlaylistsState statuses={s.statuses} />
      {pct != null && <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label={t('Remplacer la vidéo')}><span style={{ width: `${pct}%` }} /></div>}
      {err && <Msg kind="err">{err}</Msg>}
      {buttons && (
        <div className="row" style={{ gap: 8 }}>
          {can.editOnline && <button type="button" className="btn btn-sm" disabled={busy} onClick={onEdit}>{t('Modifier sur YouTube')}</button>}
          {can.cover && <FileButton label={t('Changer la miniature')} accept={COVER_ACCEPT} busy={busy} onFile={f => act(() => putCover(item.post_id, f))} />}
          {can.replace && <FileButton label={t('Remplacer la vidéo')} accept={VIDEO_ACCEPT} busy={busy} onFile={replace} />}
          {can.unpublish && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={unpublish}>{t('Dépublier')}</button>}
        </div>
      )}
      {can.cover && <span className="field-hint">{t('JPEG ou PNG, 1280 × 720 conseillé. Même image pour toute la publication, couverture Instagram comprise.')}</span>}
    </div>
  )
}

function FileButton({ label, accept, busy, onFile }: { label: string; accept: string; busy: boolean; onFile: (f: File) => void }) {
  return (
    <label className="btn btn-sm" aria-disabled={busy}>
      {label}
      <input type="file" accept={accept} className="sr-only" disabled={busy}
             onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onFile(f) }} />
    </label>
  )
}

const TONE_CLASS: Record<YouTubeItemStatus['tone'], string> = { ok: 'status-ok', muted: 'muted', warn: 'status-warn', danger: 'status-danger' }

/** État d'une piste, d'une playlist ou du premier commentaire, avec le message de YouTube ou de cm. */
function ItemState({ status }: { status: YouTubeItemStatus }) {
  return (
    <span className={`tiny ${TONE_CLASS[status.tone]}`}>
      {t(status.label)}{status.detail ? ` · ${t(status.detail)}` : ''}
    </span>
  )
}

function PlaylistsState({ statuses }: { statuses: YouTubeUploadStatuses }) {
  const { playlists, firstComment } = statuses
  return (
    <>
      {playlists.length > 0 && (
        <div className="col" style={{ gap: 4 }}>
          <span className="small strong">{t('Playlists')}</span>
          {playlists.map(p => (
            <div key={p.key} className="col" style={{ gap: 0 }}>
              <span className="small ellipsis">{p.name}</span>
              <ItemState status={p.status} />
            </div>
          ))}
        </div>
      )}
      {firstComment && (
        <div className="col" style={{ gap: 0 }}>
          <span className="small strong">{t('Premier commentaire')}</span>
          <ItemState status={firstComment} />
        </div>
      )}
    </>
  )
}

/** Sous-titres de la cible : listés avec leur état, retirés, ajoutés (un nouveau fichier remplace celui de sa langue). */
function Captions({ targetId, captions, busy, act }: { targetId: number; captions: YouTubeCaptionRow[]; busy: boolean; act: Act }) {
  const [language, setLanguage] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const problems = file ? captionsProblems([{ language, file }]) : []
  const add = () => file && act(async () => { await putCaptions(targetId, language.trim(), file); setFile(null); setLanguage('') })
  return (
    <div className="col" style={{ gap: 6 }}>
      <span className="small strong">{t('Sous-titres')}</span>
      {!captions.length && <span className="small muted">{t('Aucun fichier de sous-titres.')}</span>}
      {captions.map(c => (
        <div key={c.language} className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
          <span className="chip chip-sm">{c.language}</span>
          <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
            <span className="ellipsis small">{c.name}</span>
            <ItemState status={c.status} />
          </span>
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={t('Retirer {name}', { name: c.name || c.language })}
                  onClick={() => act(() => deleteCaptions(targetId, c.language), { message: t('Retirer les sous-titres « {language} » de la vidéo ?', { language: c.language }), confirmLabel: t('Retirer'), danger: true })}>
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
      <div className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
        <input className="input" style={{ width: 80 }} value={language} disabled={busy} autoComplete="off" spellCheck={false} placeholder="fr"
               aria-label={t('Langue des sous-titres')} onChange={e => setLanguage(e.target.value)} />
        <FileButton label={file ? file.name : t('Choisir un fichier')} accept=".srt,.vtt" busy={busy} onFile={setFile} />
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || !file || problems.length > 0} onClick={add}>{t('Ajouter')}</button>
      </div>
      {problems.length > 0 && <span className="field-hint" role="alert">{t(problems[0])}</span>}
      <span className="field-hint">{t('.srt ou .vtt, 2 Mo au plus. Un nouveau fichier remplace celui de sa langue.')}</span>
    </div>
  )
}

function TargetForm({ item, common, duration, targets, onDone, onCancel }: {
  item: TargetItem; common: string; duration: number | null | undefined; targets: readonly Target[] | undefined
  onDone: (applied: string[]) => void; onCancel: () => void
}) {
  const { config } = useSession()
  const s = targetState(item)
  const [initial] = useState(() => ({ opts: initialOpts(item.options, s.released), when: toLocalInput(new Date(item.scheduled_at)) }))
  const [o, setO] = useState(initial.opts)
  const [when, setWhen] = useState(initial.when)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const frozen = frozenOpts(s.released, s.uploaded)
  const formatFrozen = !onlineEditable('format', s.released, s.uploaded)
  const set = (p: Partial<YouTubeOpts>) => setO(v => ({ ...v, ...withoutFrozen(p, frozen) }))
  const problems = editProblems(o, when, config)
  const apply = useApplyOthers(item.id, targets)
  const save = async () => {
    const body = targetPatch({ initial: initial.opts, edited: o, initialWhen: initial.when, when, released: s.released, uploaded: s.uploaded })
    if (!body) { onCancel(); return }
    setBusy(true); setErr('')
    try {
      const r = await patchTarget(item.id, apply.others ? { ...body, others: apply.others } : body)
      onDone(apply.summary(r.others))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 10 }}>
      {!s.released && <label className="field">{t('Date et heure')}<input className="input" type="datetime-local" value={when} disabled={busy} onChange={e => setWhen(e.target.value)} /></label>}
      <FormatField name={`yt-format-${item.id}`} format={o.format} choice={formatChoices(duration, config)} disabled={busy || formatFrozen}
                   hint={formatFrozen ? YT_NOTIFY_FROZEN_HINT : undefined} onChange={format => set({ format })} />
      <TextFields o={o} set={set} busy={busy} common={common} title={item.title} released={s.released} name={`yt-kids-${item.id}`} />
      <YouTubeStudioFields o={o} set={set} busy={busy} playlistsOn={config?.features?.youtube_playlists === true} captionsOn={false}
                           frozen={{ notify: frozen.includes('notify'), firstComment: frozen.includes('firstComment') }} />
      <ApplyOthers state={apply} busy={busy} />
      {problems.length > 0 && <Msg kind="err">{t(problems[0])}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={onCancel}>{t('Annuler')}</button>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || problems.length > 0} onClick={save}>{t('Enregistrer')}</button>
      </div>
    </div>
  )
}

interface TextProps { o: YouTubeOpts; set: (p: Partial<YouTubeOpts>) => void; busy: boolean; common: string; title: string; released: boolean; name: string }

/** Titre (vide : celui de la publication), visibilité, description, mots-clés, public enfant. */
function TextFields({ o, set, busy, common, title, released, name }: TextProps) {
  return (
    <>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field grow" style={{ flex: '1 1 220px' }}>{t('Titre YouTube')}
          <input className="input" value={o.title || title.slice(0, YT_TITLE_MAX)} maxLength={YT_TITLE_MAX} disabled={busy} onChange={e => set({ title: e.target.value === title ? '' : e.target.value })} placeholder={t('Le titre de la vidéo')} />
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Visibilité')}
          <select className="select" value={o.visibility} disabled={busy} onChange={e => set({ visibility: e.target.value as YouTubeVisibility })}>
            {visibilityChoices(released).map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </label>
      </div>
      {o.visibility === 'scheduled' && <span className="field-hint">{t('Privée sur YouTube jusqu’à l’heure de la publication, puis publique.')}</span>}
      <OwnText label={t('Description YouTube')} value={o.description} common={common} onChange={v => set({ description: v })} busy={busy} max={YT_DESCRIPTION_MAX_BYTES} />
      <label className="field">{t('Mots-clés')}<input className="input" value={o.tags} disabled={busy} onChange={e => set({ tags: e.target.value })} />
        <span className="field-hint">{t('Séparés par des virgules.')}</span></label>
      <fieldset className="row" style={{ gap: 20 }}>
        <legend>{t('Conçue pour les enfants ? (obligatoire)')}</legend>
        <label className="check"><input type="radio" name={name} checked={o.kids === 'yes'} onChange={() => set({ kids: 'yes' })} disabled={busy} />{t('Oui')}</label>
        <label className="check"><input type="radio" name={name} checked={o.kids === 'no'} onChange={() => set({ kids: 'no' })} disabled={busy} />{t('Non')}</label>
      </fieldset>
    </>
  )
}
