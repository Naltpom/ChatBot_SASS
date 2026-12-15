// Tickets des user stories (Administration → User stories) : suivi en direct de l'historique, fil « Historique » de
// toutes les stories, et, dans une story, sa frise (changements, commentaires et fichiers entrelacés), la boîte de
// commentaire et le dépôt de fichiers (images, SVG, PDF, source Mermaid). Les changements viennent d'une personne
// (session superadmin) ou de Claude par le jeton de service (routine, docs/CM_ROUTINES.md → « User stories (routine) »).
// Contrats : api/src/cm/apps/admin/admin/router.py et api/src/cm/apps/admin/user_stories/service.py ; règles sans React : stories-live.ts.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ClipboardEvent, type DragEvent, type KeyboardEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { type StoryActor, type StoryEvent, type StoryMedia, type StoryPriority, type StoryStatus, type UserStoryDetail } from '../../../lib/admin-public-api'
import { addStoryComment, deleteStoryMedia, fetchStoryMedia, getStoryHistory, getUserStory, uploadStoryMedia } from '../api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { fmtAgo, fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import {
  FEED_PAGE, FOLLOW_MAX_PAGES, FOLLOW_PAGE, LIVE_POLL_MS, MEDIA_ACCEPT, excerpt, fileProblem, firstEventId, followFrom,
  lastEventId, mergeEvents, previewable, sizeParts, timeline, unseen,
} from './stories-live'
import { NewsBody } from '../../espace/news'
import { Pill, errorText, useAdmin } from '../shared'
import {
  STORY_PRIORITY_LABEL as PRIORITY_LABEL, STORY_PRIORITY_TONE as PRIORITY_TONE,
  STORY_STATUS_LABEL as STATUS_LABEL, STORY_STATUS_TONE as STATUS_TONE,
} from './stories-meta'

const LIST = '/admin/user-stories'
const visible = () => typeof document === 'undefined' || document.visibilityState === 'visible'

/** Re-rendu toutes les 30 s (« il y a 2 min » reste juste). */
function useNow(ms = 30000) {
  const [, setN] = useState(0)
  useEffect(() => { const id = window.setInterval(() => setN(n => n + 1), ms); return () => window.clearInterval(id) }, [ms])
}

export interface LiveHistory {
  events: StoryEvent[] | null; live: boolean; more: boolean; loadingMore: boolean; loadOlder: () => void
}

/** Fil des changements suivi en direct : relu toutes les 5 s tant que l'onglet est visible (et dès qu'il le
 *  redevient), à partir du dernier événement reçu (`after_id`, avec un petit recouvrement, page après page : ni trou
 *  ni doublon). `onNew` reçoit les nouveaux
 *  événements (pas ceux du premier chargement). */
export function useLiveHistory(onNew: (events: StoryEvent[]) => void): LiveHistory {
  const [events, setEvents] = useState<StoryEvent[] | null>(null)
  const [live, setLive] = useState(true)
  const [more, setMore] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const last = useRef<number | null>(null)
  const oldest = useRef<number | null>(null)
  const seen = useRef(new Set<number>())
  const notify = useRef(onNew)
  useLayoutEffect(() => { notify.current = onNew })
  useEffect(() => {
    let stopped = false
    let busy = false
    const tick = async () => {
      if (busy || stopped || !visible()) return
      busy = true
      try {
        if (last.current === null) {
          const first = await getStoryHistory({ limit: FEED_PAGE })
          if (stopped) return
          last.current = lastEventId(first)
          oldest.current = firstEventId(first)
          for (const e of first) seen.current.add(e.id)
          setEvents(first)
          setMore(first.length >= FEED_PAGE)
        } else {
          // Les 100 premiers après le curseur (moins un recouvrement), page après page jusqu'à une page
          // incomplète : rien n'est sauté après une pause, ni un événement commité dans le désordre.
          let after = followFrom(last.current)
          const got: StoryEvent[] = []
          for (let i = 0; i < FOLLOW_MAX_PAGES; i++) {
            const page = await getStoryHistory({ after_id: after, limit: FOLLOW_PAGE })
            if (stopped) return
            got.push(...page)
            if (page.length < FOLLOW_PAGE) break
            after = lastEventId(page)
          }
          const fresh = unseen(got, seen.current)
          if (fresh.length) {
            for (const e of fresh) seen.current.add(e.id)
            last.current = Math.max(last.current, lastEventId(fresh))
            setEvents(prev => mergeEvents(prev || [], fresh))
            notify.current(fresh)
          }
        }
        setLive(true)
      } catch {
        if (!stopped) setLive(false)
      } finally {
        busy = false
      }
    }
    tick()
    const id = window.setInterval(tick, LIVE_POLL_MS)
    const onVis = () => { if (visible()) tick() }
    document.addEventListener('visibilitychange', onVis)
    return () => { stopped = true; window.clearInterval(id); document.removeEventListener('visibilitychange', onVis) }
  }, [])
  const loadOlder = useCallback(() => {
    if (oldest.current === null || loadingMore) return
    setLoadingMore(true)
    getStoryHistory({ before_id: oldest.current, limit: FEED_PAGE })
      .then(page => {
        const first = firstEventId(page)
        if (first !== null) oldest.current = Math.min(oldest.current ?? first, first)
        for (const e of page) seen.current.add(e.id)
        setEvents(prev => mergeEvents(prev || [], page))
        setMore(page.length >= FEED_PAGE)
      })
      .catch(() => setLive(false))
      .finally(() => setLoadingMore(false))
  }, [loadingMore])
  return { events, live, more, loadingMore, loadOlder }
}

/** Nom de l'auteur : la personne, ou Claude et le client du jeton de service. */
export function actorName(a: StoryActor): string {
  if (a.kind === 'service') return t('Claude (jeton de service · {client})', { client: a.client || 'claude-cloud' })
  return a.name || t('Personne supprimée')
}

function ActorBadge({ actor }: { actor: StoryActor }) {
  if (actor.kind === 'service') return <span className="adm-actor adm-actor-bot" aria-hidden="true"><Icon name="bolt" size={14} /></span>
  const initials = (actor.name || '?').split(/[\s@.]+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('')
  return <span className="adm-actor" aria-hidden="true">{initials || '?'}</span>
}

const statusPill = (v: string | null) => (v && v in STATUS_LABEL
  ? <Pill tone={STATUS_TONE[v as StoryStatus]} dot>{t(STATUS_LABEL[v as StoryStatus])}</Pill>
  : <span className="adm-tag">{v || '—'}</span>)
const priorityPill = (v: string | null) => (v && v in PRIORITY_LABEL
  ? <Pill tone={PRIORITY_TONE[v as StoryPriority]}>{t(PRIORITY_LABEL[v as StoryPriority])}</Pill>
  : <span className="adm-tag">{v || '—'}</span>)
const Arrow = () => <span className="adm-ev-arrow" aria-label={t('devient')}>→</span>

/** Ce qui a changé, en une phrase (sans l'auteur). */
export function EventText({ e, withExcerpt = true }: { e: StoryEvent; withExcerpt?: boolean }): ReactNode {
  switch (e.kind) {
    case 'created': return <>{t('a créé la story')}</>
    case 'deleted': return <>{t('a supprimé la story')}</>
    case 'status': return <>{t('a changé l’état')} {statusPill(e.old_value)} <Arrow /> {statusPill(e.new_value)}</>
    case 'priority': return <>{t('a changé la priorité')} {priorityPill(e.old_value)} <Arrow /> {priorityPill(e.new_value)}</>
    case 'comment': return <>{t('a commenté')}{withExcerpt && e.new_value && <span className="adm-ev-quote">{excerpt(e.new_value)}</span>}</>
    case 'media': return e.field === 'removed'
      ? <>{t('a retiré le fichier {file}', { file: e.old_value || '' })}</>
      : <>{t('a joint le fichier {file}', { file: e.new_value || '' })}</>
    case 'edited':
      if (e.field === 'title') return <>{t('a renommé la story')}{withExcerpt && <span className="adm-ev-quote">« {excerpt(e.new_value, 100)} »</span>}</>
      if (e.field === 'area') {
        return <>{t('a changé le domaine')} <span className="adm-tag">{e.old_value ? `#${e.old_value}` : t('aucun')}</span> <Arrow /> <span className="adm-tag">{e.new_value ? `#${e.new_value}` : t('aucun')}</span></>
      }
      if (e.field === 'story') return <>{t('a modifié le récit')}</>
      if (e.field === 'details') return <>{t('a modifié les détails')}</>
      return <>{t('a modifié {field}', { field: e.field || '' })}</>
    default: return <>{e.kind}</>
  }
}

function When({ iso }: { iso: string }) {
  return <time className="tiny muted" dateTime={iso} title={fmtDateTime(iso)}>{fmtAgo(iso)}</time>
}

function LiveDot({ live }: { live: boolean }) {
  return (
    <span className={`adm-live${live ? '' : ' off'}`} role="status">
      <i aria-hidden="true" />{live ? t('En direct') : t('Hors ligne : nouvel essai dans 5 s')}
    </span>
  )
}

/** Fil « Historique » de toutes les stories, le plus récent d'abord. */
export function HistoryFeed({ h }: { h: LiveHistory }) {
  useNow()
  return (
    <section className="card adm-feed" aria-labelledby="st-feed">
      <div className="adm-feed-head">
        <h2 id="st-feed" className="adm-side-title">{t('Historique')}</h2>
        <LiveDot live={h.live} />
      </div>
      {!h.events && <Skeleton h={56} n={4} />}
      {h.events && !h.events.length && <p className="small muted">{t('Aucun changement pour l’instant.')}</p>}
      {h.events && h.events.length > 0 && (
        <ol className="adm-feed-list">
          {h.events.map(e => (
            <li key={e.id} className="adm-feed-item">
              <ActorBadge actor={e.actor} />
              <div className="adm-feed-body">
                <p className="adm-feed-line"><strong>{actorName(e.actor)}</strong> <EventText e={e} /></p>
                <p className="adm-feed-meta">
                  {e.story_id
                    ? <Link to={`${LIST}/${e.story_id}`} className="adm-feed-story">#{e.story_ref} {e.story_title || ''}</Link>
                    : <span className="adm-feed-story adm-feed-gone" title={t('Story supprimée')}>#{e.story_ref} {e.story_title || ''}</span>}
                  <span aria-hidden="true">·</span><When iso={e.created_at} />
                </p>
              </div>
            </li>
          ))}
        </ol>
      )}
      {h.more && <button type="button" className="btn btn-sm adm-feed-more" disabled={h.loadingMore} onClick={h.loadOlder}>{t('Voir les changements plus anciens')}</button>}
    </section>
  )
}

/** Dernier changement, en une ligne au-dessus du tableau ; ouvre le fil complet. */
export function LiveStrip({ h, onOpen }: { h: LiveHistory; onOpen: () => void }) {
  useNow()
  const e = h.events?.[0]
  if (!e) return null
  return (
    <button type="button" className="adm-livestrip" onClick={onOpen} title={t('Voir l’historique')}>
      <LiveDot live={h.live} />
      <span className="adm-livestrip-text"><strong>{actorName(e.actor)}</strong> <EventText e={e} withExcerpt={false} /> · #{e.story_ref} {e.story_title || ''}</span>
      <When iso={e.created_at} />
    </button>
  )
}

// ---------- Fichiers joints ----------

const sizeText = (b: number) => { const [n, u] = sizeParts(b); return u === 'o' ? t('{n} o', { n }) : u === 'Ko' ? t('{n} Ko', { n }) : t('{n} Mo', { n }) }

/** Adresse blob: du contenu d'un fichier joint (lu avec la session, jamais par une adresse publique). */
function useMediaBlob(m: StoryMedia, enabled: boolean) {
  const [url, setUrl] = useState<string | null>(null)
  const [text, setText] = useState<string | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!enabled) return
    let gone = false
    let made: string | null = null
    fetchStoryMedia(m.url).then(async blob => {
      if (gone) return
      if (m.kind === 'mermaid') { setText(await blob.text()); return }
      made = URL.createObjectURL(blob)
      setUrl(made)
    }).catch(e => { if (!gone) setErr(errorText(e)) })
    return () => { gone = true; if (made) URL.revokeObjectURL(made) }
  }, [m.url, m.kind, enabled])
  return { url, text, err }
}

/** Télécharge un fichier joint (SVG compris : jamais ouvert dans un onglet de cm). */
async function download(m: StoryMedia) {
  const blob = await fetchStoryMedia(m.url)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = m.filename; a.rel = 'noopener'
  document.body.append(a); a.click(); a.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 60000)
}

function MediaTile({ m, onDelete }: { m: StoryMedia; onDelete: (m: StoryMedia) => void }) {
  const auto = m.kind === 'image' || m.kind === 'svg' || m.kind === 'mermaid'
  const { url, text, err } = useMediaBlob(m, auto)
  const [busy, setBusy] = useState(false)
  const [fail, setFail] = useState('')
  const [copied, setCopied] = useState(false)
  const save = async () => { setBusy(true); setFail(''); try { await download(m) } catch (e) { setFail(errorText(e)) } finally { setBusy(false) } }
  const open = async () => {
    // PDF : lu dans un nouvel onglet par le lecteur du navigateur (isolé de la page).
    const w = window.open('', '_blank')
    try { const blob = await fetchStoryMedia(m.url); const u = URL.createObjectURL(blob); if (w) w.location.href = u; else window.location.href = u }
    catch (e) { w?.close(); setFail(errorText(e)) }
  }
  const copy = async () => { if (!text) return; try { await navigator.clipboard.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 1500) } catch { /* presse-papiers refusé */ } }
  return (
    <figure className={`adm-media adm-media-${m.kind}`}>
      {(m.kind === 'image' || m.kind === 'svg') && (
        <div className="adm-media-view">
          {url
            ? (m.kind === 'image'
              ? <a href={url} target="_blank" rel="noreferrer" title={t('Ouvrir l’image')}><img src={url} alt={m.caption || m.filename} loading="lazy" /></a>
              : <img src={url} alt={m.caption || m.filename} loading="lazy" />)
            : err ? <span className="small muted">{err}</span> : <Skeleton h={120} />}
        </div>
      )}
      {m.kind === 'mermaid' && (
        <div className="adm-media-code">
          <div className="adm-media-code-head"><span className="tiny muted">{t('Diagramme Mermaid (source)')}</span>
            {text && <button type="button" className="linkbtn tiny" onClick={copy}>{copied ? t('Copié') : t('Copier')}</button>}</div>
          {text !== null ? <pre><code>{text}</code></pre> : err ? <span className="small muted">{err}</span> : <Skeleton h={80} />}
        </div>
      )}
      <figcaption className="adm-media-foot">
        <span className="adm-media-name"><Icon name={m.kind === 'image' || m.kind === 'svg' ? 'image' : 'text'} size={14} />
          <span className="ellipsis" title={m.filename}>{m.filename}</span><span className="tiny muted">{sizeText(m.size)}</span></span>
        {m.caption && <span className="small adm-media-caption">{m.caption}</span>}
        <span className="adm-media-actions">
          {m.kind === 'pdf' && <button type="button" className="btn btn-sm" onClick={open}><Icon name="external" size={14} />{t('Ouvrir')}</button>}
          <button type="button" className="btn btn-ghost btn-sm icon-btn" disabled={busy} onClick={save} aria-label={t('Télécharger {file}', { file: m.filename })} title={t('Télécharger')}><Icon name="download" size={16} /></button>
          <button type="button" className="btn btn-ghost btn-sm icon-btn btn-danger" onClick={() => onDelete(m)} aria-label={t('Retirer {file}', { file: m.filename })} title={t('Retirer')}><Icon name="trash" size={16} /></button>
        </span>
        {m.kind === 'svg' && <span className="tiny muted">{t('SVG : affiché comme image, téléchargé sans être ouvert.')}</span>}
        {fail && <span className="small adm-err-text">{fail}</span>}
      </figcaption>
    </figure>
  )
}

// ---------- Boîte de commentaire et dépôt de fichiers ----------

interface Staged { key: number; file: File; caption: string; preview: string | null }
let stagedKey = 0

function Composer({ storyId, onSent }: { storyId: number; onSent: () => void }) {
  const run = useAdmin()
  const [body, setBody] = useState('')
  const [tab, setTab] = useState<'write' | 'preview'>('write')
  const [files, setFiles] = useState<Staged[]>([])
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const filesRef = useRef(files)
  useLayoutEffect(() => { filesRef.current = files })
  // Commentaire déjà publié dont les fichiers ne sont pas tous partis (envoi refusé) : un nouvel essai les joint
  // encore à CE commentaire. Oublié quand il ne reste plus de fichier en attente.
  const pending = useRef<number | null>(null)
  useEffect(() => { if (!files.length) pending.current = null }, [files.length])
  useEffect(() => () => { for (const s of filesRef.current) if (s.preview) URL.revokeObjectURL(s.preview) }, [])
  const add = (list: FileList | File[] | null) => {
    if (!list) return
    const bad: string[] = []
    const next: Staged[] = []
    for (const f of Array.from(list)) {
      // Capture collée sans nom (« image.png ») : on lui en donne un.
      const file = f.name ? f : new File([f], `capture-${Date.now()}.png`, { type: f.type })
      const why = fileProblem(file.name, file.size)
      if (why === 'type') bad.push(t('{file} : type refusé (PNG, JPEG, WebP, GIF, SVG, PDF ou Mermaid .mmd/.txt).', { file: file.name }))
      else if (why === 'size') bad.push(t('{file} : 10 Mo au plus.', { file: file.name }))
      else if (why === 'empty') bad.push(t('{file} : fichier vide.', { file: file.name }))
      else next.push({ key: ++stagedKey, file, caption: '', preview: previewable(file.name) ? URL.createObjectURL(file) : null })
    }
    setErr(bad.join(' '))
    if (next.length) setFiles(cur => [...cur, ...next])
  }
  const unstage = (key: number) => setFiles(cur => cur.filter(s => { if (s.key === key && s.preview) URL.revokeObjectURL(s.preview); return s.key !== key }))
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files) }
  const paste = (e: ClipboardEvent) => {
    const pasted = Array.from(e.clipboardData.files || [])
    if (pasted.length) { e.preventDefault(); add(pasted) }
  }
  const ready = !!(body.trim() || files.length) && !busy
  const send = async () => {
    if (!ready) return
    setBusy(true); setErr('')
    try {
      if (body.trim()) {
        const c = await run(() => addStoryComment(storyId, body))
        pending.current = c.id
        setBody(''); setTab('write')
      }
      for (const s of filesRef.current) {
        await run(() => uploadStoryMedia(storyId, s.file, { caption: s.caption, comment_id: pending.current }))
        unstage(s.key)
      }
      pending.current = null
    } catch (e) {
      setErr(errorText(e))
    } finally {
      setBusy(false)
      onSent()
    }
  }
  const keys = (e: KeyboardEvent) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send() } }
  return (
    <div className="adm-composer">
      <div className="field-row">
        <label htmlFor={`st-comment-${storyId}`} className="strong small">{t('Ajouter un commentaire')}</label>
        <Seg<'write' | 'preview'> label={t('Commentaire')} value={tab} onChange={setTab} options={[['write', t('Écrire')], ['preview', t('Aperçu')]]} />
      </div>
      {tab === 'preview'
        ? <div className="adm-md-preview adm-comment-preview">{body.trim() ? <NewsBody text={body} /> : <span className="muted">{t('Rien à prévisualiser.')}</span>}</div>
        : <textarea id={`st-comment-${storyId}`} className="input textarea adm-comment-input" value={body} maxLength={10000} disabled={busy}
                    placeholder={t('Markdown : **gras**, - liste, `code`. Collez une capture pour la joindre.')}
                    onChange={e => setBody(e.target.value)} onPaste={paste} onKeyDown={keys} />}
      <div className={`adm-drop${over ? ' over' : ''}`} onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop}>
        <Icon name="upload" />
        <span className="small">{t('Déposez une image, un SVG, un PDF ou un diagramme Mermaid (.mmd), 10 Mo au plus.')}</span>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => input.current?.click()}>{t('Choisir un fichier')}</button>
        <input ref={input} type="file" multiple accept={MEDIA_ACCEPT} hidden onChange={e => { add(e.target.files); e.target.value = '' }} />
      </div>
      {files.length > 0 && (
        <ul className="adm-staged">
          {files.map(s => (
            <li key={s.key}>
              {s.preview ? <img src={s.preview} alt="" /> : <span className="adm-staged-icon"><Icon name="text" /></span>}
              <div className="adm-staged-main">
                <span className="small strong ellipsis" title={s.file.name}>{s.file.name} <span className="tiny muted">{sizeText(s.file.size)}</span></span>
                <input className="input" value={s.caption} maxLength={500} placeholder={t('Légende (facultatif)')} aria-label={t('Légende de {file}', { file: s.file.name })}
                       onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); send() } }}
                       onChange={e => setFiles(cur => cur.map(x => (x.key === s.key ? { ...x, caption: e.target.value } : x)))} />
              </div>
              <button type="button" className="btn btn-ghost btn-sm icon-btn" disabled={busy} onClick={() => unstage(s.key)} aria-label={t('Retirer {file}', { file: s.file.name })}><Icon name="close" size={16} /></button>
            </li>
          ))}
        </ul>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-composer-actions">
        <span className="tiny muted only-desktop">{t('Ctrl+Entrée pour envoyer')}</span>
        <button type="button" className="btn btn-primary btn-sm" disabled={!ready} onClick={send}>
          {busy ? t('Envoi…') : body.trim() ? t('Commenter') : files.length > 1 ? t('Joindre {n} fichiers', { n: files.length }) : t('Joindre le fichier')}
        </button>
      </div>
    </div>
  )
}

// ---------- Frise d'une story ----------

/** Suivi d'une story : frise (changements, commentaires, fichiers) relue quand le fil en direct la touche, puis la
 *  boîte de commentaire. `bump` : derniers événements reçus en direct (toutes stories). */
export function StoryTicket({ storyId, bump }: { storyId: number; bump: { n: number; refs: number[] } }) {
  const run = useAdmin()
  const [d, setD] = useState<UserStoryDetail | null>(null)
  const [err, setErr] = useState('')
  useNow()
  const reload = useCallback(() => getUserStory(storyId).then(setD).catch(() => { /* gardé : prochain essai au prochain changement */ }), [storyId])
  useEffect(() => { run(() => getUserStory(storyId)).then(setD).catch(e => setErr(errorText(e))) }, [run, storyId])
  useEffect(() => { if (bump.n && bump.refs.includes(storyId)) reload() }, [bump, storyId, reload])
  const removeMedia = async (m: StoryMedia) => {
    if (!await confirmDialog({ message: t('Retirer le fichier « {file} » ?', { file: m.filename }), confirmLabel: t('Retirer'), danger: true })) return
    try { await run(() => deleteStoryMedia(storyId, m.id)); reload() } catch (e) { setErr(errorText(e)) }
  }
  const entries = d ? timeline(d) : []
  return (
    <section className="card adm-ticket" aria-labelledby="st-track">
      <div className="adm-feed-head">
        <h2 id="st-track" className="adm-side-title">{t('Suivi')}</h2>
        {d && <span className="tiny muted">{t('{c} commentaire(s) · {m} fichier(s)', { c: d.comments.length, m: d.media.length })}</span>}
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {!d && !err && <Skeleton h={48} n={3} />}
      {d && (
        <ol className="adm-tl">
          {entries.map(x => {
            if (x.type === 'event') {
              return (
                <li key={x.key} className="adm-tl-event">
                  <ActorBadge actor={x.event.actor} />
                  <p><strong>{actorName(x.event.actor)}</strong> <EventText e={x.event} /> <span aria-hidden="true">·</span> <When iso={x.at} /></p>
                </li>
              )
            }
            if (x.type === 'comment') {
              const c = x.comment
              return (
                <li key={x.key} className={`adm-tl-comment${c.author.kind === 'service' ? ' by-service' : ''}`}>
                  <ActorBadge actor={c.author} />
                  <div className="adm-tl-bubble">
                    <p className="adm-tl-head"><strong>{actorName(c.author)}</strong> <When iso={c.created_at} />
                      {c.edited_at && <span className="tiny muted">{t('(modifié)')}</span>}</p>
                    <NewsBody text={c.body} />
                    {x.media.length > 0 && <div className="adm-media-grid">{x.media.map(m => <MediaTile key={m.id} m={m} onDelete={removeMedia} />)}</div>}
                  </div>
                </li>
              )
            }
            return (
              <li key={x.key} className="adm-tl-file">
                <ActorBadge actor={x.media.uploaded_by} />
                <div className="adm-tl-filebody">
                  <p><strong>{actorName(x.media.uploaded_by)}</strong> {t('a joint un fichier')} <span aria-hidden="true">·</span> <When iso={x.at} /></p>
                  <MediaTile m={x.media} onDelete={removeMedia} />
                </div>
              </li>
            )
          })}
        </ol>
      )}
      {d && <Composer storyId={storyId} onSent={reload} />}
    </section>
  )
}
