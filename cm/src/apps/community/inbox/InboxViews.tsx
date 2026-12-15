// Onglet « À traiter » de la page Commentaires, trois façons de vider la boîte :
// - Fil : tous les commentaires, du plus récent au plus ancien, et « Tout marquer comme lu » ;
// - Par vidéo : les vidéos qui ont des commentaires à traiter (la plus récemment commentée d'abord), puis le fil d'une
//   vidéo et « Tout lire pour cette vidéo » ;
// - Un par un : tri rapide, un commentaire à la fois, vidéo par vidéo (même ordre) : Répondre, « Lu → suivant »,
//   Passer ; clavier (L ou →, S, R, ←) et glisser à gauche sur mobile.
// Tout suit la barre de comptes (groupe, compte). « Lu » = statut `ignored` côté API (POST /inbox/comments/read).
// Étiquettes (docs/CM_FLAGS.md) : filtre du fil (Toutes · À classer · À confirmer · avec une étiquette · sans une
// étiquette, gardé dans l'adresse : ?cetiq=), suivi par « Tout marquer comme lu » ; la 4e vue « Trier » est dans
// InboxSort.tsx.
// « Masquer les traités MCP » (fonction `agent_status`, case de l'onglet : CommentsPage.tsx) : `agent = 'todo'` passé
// aux trois vues (commentaires pas encore traités par un agent) et suivi par « Tout marquer comme lu ».
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError, PLATFORM_LABEL, type Comment } from '../../../lib/api'
import { refreshUnread } from '../api'
import { getCommentsPage } from '../api'
import { commentAction, getInboxVideos, markCommentsRead, type AgentFilter, type FlagFilter, type InboxVideo } from '../api'
import { getFlags, type Flag } from '../api'
import { CommentCard } from './CommentCard'
import { flagLabel, useFlagsOn } from '../flags'
import { confirmDialog } from '../../../ui/confirm'
import { LiveCount, SearchBox, SortControl, useListState, useMorePages } from '../../../ui/list'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { fmtAgo } from '../../../lib/format'
import { useLoad, useSession } from '../../../lib/session'
import { useChanged, useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'

const STATUS: [string, string][] = [['todo', 'À traiter'], ['replied', 'Répondus'], ['contacted', 'Contactés'], ['hidden', 'Masqués'], ['ignored', 'Lus'], ['all', 'Tous']]
const errText = (e: unknown) => (e as ApiError)?.data?.message || (e as Error)?.message || t('Erreur')

// Filtre d'étiquettes du fil : valeurs spéciales avec un tiret (jamais dans une clé, faite de [a-z0-9_]), une clé
// (avec cette étiquette), ou « ! » + une clé (sans cette étiquette : no_flags).
const UNCLASSIFIED = 'a-classer', UNCONFIRMED = 'a-confirmer', WITHOUT = '!'
const FLAG_PARAM = 'cetiq'
/** Paramètres de GET /inbox/comments (et de « Tout marquer comme lu ») pour un filtre. */
function flagQuery(filter: string): FlagFilter {
  if (!filter) return {}
  if (filter === UNCLASSIFIED) return { unclassified: '1' }
  if (filter === UNCONFIRMED) return { unconfirmed: '1' }
  if (filter.startsWith(WITHOUT)) return { no_flags: filter.slice(WITHOUT.length) }
  return { flags: filter }
}

/** Le fil (toute la boîte, ou une vidéo avec `video`). `total` : nombre de commentaires à traiter du périmètre, pour le
 *  bouton « Tout marquer comme lu (N) ». */
export function InboxFeed({ canEdit, total, video, onBack, onRead, agent }:
  { canEdit: boolean; total?: number | null; video?: InboxVideo; onBack?: () => void; onRead?: () => void; agent?: AgentFilter }) {
  const { scope } = useSession()
  const [st, setSt] = useState('todo')
  const list = useListState<'recent' | 'likes'>('recent', () => 'desc', 'c')
  // Filtre d'étiquettes (fonction ouverte seulement), dans l'adresse comme la recherche et le tri.
  const flagsOn = useFlagsOn()
  const [params, setParams] = useSearchParams()
  const catalog = useLoad(s => (flagsOn ? getFlags(s.org, { account: s.scope ? null : s.account, status: 'all' }) : Promise.resolve([] as Flag[])), [flagsOn])
  const flagFilter = flagsOn ? params.get(FLAG_PARAM) || '' : ''
  const setFlagFilter = (v: string) => setParams(prev => { const p = new URLSearchParams(prev); if (v) p.set(FLAG_PARAM, v); else p.delete(FLAG_PARAM); return p }, { replace: true })
  const fq = flagQuery(flagFilter)
  const usable = (catalog.data || []).filter(f => f.status === 'active' || f.status === 'proposed')
  const opts = { status: st, q: list.q || undefined, sort: list.sort, order: list.order, media: video?.media, agent, ...fq }
  const fkey = JSON.stringify(fq) + (agent || '')
  const first = useLoad(s => getCommentsPage(s, opts), [st, list.q, list.sort, list.order, video?.media, fkey])
  const { sentinel, ...pages } = useMorePages(first.data, cursor => getCommentsPage(scope, { ...opts, cursor }), [scope, st, list.q, list.sort, list.order, video?.media, fkey])
  const [changed, setChanged] = useState<Record<number, Comment | null>>({})
  // Heure du chargement de la liste : « Tout marquer comme lu » ne touche pas ce qui est arrivé depuis.
  const loadedAt = useRef(new Date().toISOString())
  useEffect(() => { if (first.data) loadedAt.current = new Date().toISOString() }, [first.data])
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const items = (pages.items || []).map(c => (c.id in changed ? changed[c.id] : c)).filter(Boolean) as Comment[]
  const shown = st === 'todo' ? items.filter(c => c.status === 'new' || c.pending) : items
  // Avec un filtre (étiquettes, traités MCP masqués), le total du périmètre ne vaut plus : pas de nombre.
  const left = flagFilter || agent ? null : video ? video.new : total
  const readAll = async () => {
    const n = left ?? shown.length
    const ok = await confirmDialog({
      message: flagFilter || agent
        ? t('Marquer comme lus les commentaires à traiter de ce filtre ?')
        : video
        ? t('Marquer comme lus les commentaires à traiter de « {title} » ?', { title: video.title || t('Sans titre') })
        : t('Marquer comme lus les {n} commentaires à traiter des comptes affichés ?', { n }),
      confirmLabel: t('Marquer comme lus'),
    })
    if (!ok) return
    setBusy(true); setMsg('')
    try {
      const r = await markCommentsRead(scope, { media: video?.media, before: loadedAt.current, ...(agent ? { agent } : {}) }, fq)
      setMsg(r.count > 1 ? t('{n} commentaires marqués comme lus.', { n: r.count }) : t('{n} commentaire marqué comme lu.', { n: r.count }))
      setChanged({}); first.reload(); refreshUnread(); onRead?.()
    } catch (e) { setMsg(errText(e)) } finally { setBusy(false) }
  }
  return (
    <>
      {video && (
        <div className="ivid-head">
          <button type="button" className="btn btn-sm btn-ghost" onClick={onBack}><Icon name="left" />{t('Vidéos')}</button>
          <VideoLine v={video} />
        </div>
      )}
      <div className="listbar">
        <SearchBox value={list.input} onChange={list.setInput} label={t('Rechercher (texte, pseudo, vidéo)')} />
        <select className="select select-sm" aria-label={t('Afficher')} value={st} onChange={e => setSt(e.target.value)}>
          {STATUS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
        </select>
        {flagsOn && (
          <select className="select select-sm" aria-label={t('Étiquettes')} value={flagFilter} onChange={e => setFlagFilter(e.target.value)}>
            <option value="">{t('Toutes')}</option>
            <option value={UNCLASSIFIED}>{t('À classer')}</option>
            <option value={UNCONFIRMED}>{t('À confirmer')}</option>
            {flagFilter && flagFilter !== UNCLASSIFIED && flagFilter !== UNCONFIRMED && !usable.some(f => f.key === flagFilter || WITHOUT + f.key === flagFilter) &&
              <option value={flagFilter}>{flagFilter}</option>}
            {usable.length > 0 && (
              <optgroup label={t('Avec l’étiquette')}>
                {usable.map(f => <option key={f.id} value={f.key}>{flagLabel(f)}</option>)}
              </optgroup>
            )}
            {usable.length > 0 && (
              <optgroup label={t('Sans l’étiquette')}>
                {usable.map(f => <option key={f.id} value={WITHOUT + f.key}>{t('Sans « {label} »', { label: flagLabel(f) })}</option>)}
              </optgroup>
            )}
          </select>
        )}
        <span className="sortctl"><SortControl list={list} options={[['recent', t('Date')], ['likes', t('J’aime')]]} /></span>
        {canEdit && st === 'todo' && shown.length > 0 && (
          <button type="button" className="btn btn-sm iread-all" disabled={busy} onClick={readAll}>
            <Icon name="check" size={16} />
            {video ? t('Tout lire pour cette vidéo') : left ? t('Tout marquer comme lu ({n})', { n: left > 999 ? '999+' : left }) : t('Tout marquer comme lu')}
          </button>
        )}
      </div>
      {msg && <Msg>{msg}</Msg>}
      <LiveCount n={shown.length} more={!!pages.next} what={t('commentaires')} />
      {first.error && <Msg kind="err">{first.error}</Msg>}
      {!first.data && first.loading && <Skeleton h={90} n={4} />}
      {first.data && shown.length === 0 && (
        <Empty title={st === 'todo' ? t('Rien à traiter') : t('Aucun commentaire')} icon="comment">
          {list.q ? t('Rien ne correspond à « {q} ».', { q: list.q }) : t('Les nouveaux commentaires de vos vidéos arrivent ici.')}
        </Empty>
      )}
      {shown.length > 0 && (
        <div className="cfeed">
          {shown.map(c => <CommentCard key={c.id} c={c} feed={!video} canEdit={canEdit} onChanged={n => setChanged(m => ({ ...m, [c.id]: n }))} />)}
        </div>
      )}
      <div ref={sentinel} />
      {pages.busy && <Skeleton h={70} />}
    </>
  )
}

function VideoThumb({ v }: { v: InboxVideo }) {
  return v.thumbnail_url
    ? <img className="ivid-thumb" src={v.thumbnail_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" />
    : <span className="ivid-thumb ivid-thumb-empty" aria-hidden="true"><Icon name="video" size={18} /></span>
}

function VideoLine({ v }: { v: InboxVideo }) {
  return (
    <div className="ivid-line">
      <VideoThumb v={v} />
      <div className="grow" style={{ minWidth: 0 }}>
        <div className="strong ellipsis">{v.video_id ? <Link to={`/videos/${v.video_id}`}>{v.title || t('Sans titre')}</Link> : (v.title || t('Sans titre'))}</div>
        <div className="tiny muted row-nw" style={{ gap: 6 }}>
          <PlatformLogo platform={v.platform} size={13} /><span className="ellipsis">{v.account_name || PLATFORM_LABEL[v.platform]}</span>
        </div>
      </div>
    </div>
  )
}

/** Les vidéos qui ont des commentaires à traiter ; un clic ouvre leur fil. */
export function InboxByVideo({ canEdit, onRead, agent }: { canEdit: boolean; onRead?: () => void; agent?: AgentFilter }) {
  const videos = useLoad(s => getInboxVideos(s, agent), [agent])
  const [open, setOpen] = useState<InboxVideo | null>(null)
  if (open) return <InboxFeed canEdit={canEdit} video={open} agent={agent} onBack={() => { setOpen(null); videos.reload() }} onRead={() => { onRead?.(); setOpen(null); videos.reload() }} />
  return (
    <>
      {videos.error && <Msg kind="err">{videos.error}</Msg>}
      {!videos.data && videos.loading && <Skeleton h={64} n={4} />}
      {videos.data && videos.data.length === 0 && <Empty title={t('Rien à traiter')} icon="comment">{t('Aucune vidéo n’a de commentaire à traiter.')}</Empty>}
      {videos.data && videos.data.length > 0 && (
        <ul className="card card-flush ivid-list">
          {videos.data.map(v => (
            <li key={v.media}>
              <button type="button" className="ivid-row" onClick={() => setOpen(v)}>
                <VideoThumb v={v} />
                <span className="grow col" style={{ minWidth: 0, gap: 2 }}>
                  <span className="strong ellipsis">{v.title || t('Sans titre')}</span>
                  <span className="tiny muted row-nw" style={{ gap: 6 }}>
                    <PlatformLogo platform={v.platform} size={13} /><span className="ellipsis">{v.account_name || PLATFORM_LABEL[v.platform]}</span>
                    {v.last_at && <><span aria-hidden="true">·</span><span style={{ flex: 'none' }}>{fmtAgo(v.last_at)}</span></>}
                  </span>
                </span>
                <span className="ivid-count" aria-label={v.new > 1 ? t('{n} commentaires à traiter', { n: v.new }) : t('{n} commentaire à traiter', { n: v.new })}>{v.new > 99 ? '99+' : v.new}</span>
                <Icon name="right" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

type Fate = 'read' | 'replied' | 'skipped'

/** Tri rapide : un commentaire à la fois, vidéo par vidéo (la plus récemment commentée d'abord), les plus récents
 *  d'abord dans chaque vidéo. Les commentaires sont chargés au fil de l'eau (une page de 30, vidéo après vidéo). */
export function InboxOneByOne({ canEdit, onRead, agent }: { canEdit: boolean; onRead?: () => void; agent?: AgentFilter }) {
  const { scope, orgOf } = useSession()
  const videos = useLoad(s => getInboxVideos(s, agent), [agent])
  const [queue, setQueue] = useState<Comment[]>([])
  const [pos, setPos] = useState(0)
  const [fate, setFate] = useState<Record<number, Fate>>({})
  const [err, setErr] = useState('')
  // R : ouvre la réponse du commentaire affiché seulement (`id`), jamais celle des suivants.
  const [reply, setReply] = useState<{ id: number; n: number }>({ id: 0, n: 0 })
  const [dx, setDx] = useState(0)
  // Où en est le chargement : vidéo courante et curseur de sa page suivante (null = vidéo finie).
  const src = useRef<{ vi: number; cursor: string | null; started: boolean; loading: boolean; done: boolean }>({ vi: 0, cursor: null, started: false, loading: false, done: false })
  const list = useMemo(() => videos.data || [], [videos.data])
  const [ended, setEnded] = useState(false)
  const total = list.reduce((n, v) => n + v.new, 0)

  // Périmètre ou liste des vidéos changés : on repart de zéro.
  const listChanged = useChangedOrMount(videos.data)
  if (listChanged) { setQueue([]); setPos(0); setFate({}); setEnded(list.length === 0) }
  useLayoutEffect(() => { src.current = { vi: 0, cursor: null, started: false, loading: false, done: list.length === 0 } }, [list])

  const loadMore = useCallback(async () => {
    const s = src.current
    if (s.loading || s.done) return
    s.loading = true
    try {
      while (!s.done) {
        const v = list[s.vi]
        if (!v) { s.done = true; break }
        if (s.started && !s.cursor) { s.vi++; s.started = false; continue }
        const page = await getCommentsPage(scope, { status: 'todo', media: v.media, sort: 'recent', order: 'desc', cursor: s.cursor, agent })
        if (src.current !== s) return
        s.started = true; s.cursor = page.next
        const fresh = page.items.filter(c => c.status === 'new' && !c.pending)
        if (fresh.length) setQueue(q => [...q, ...fresh.filter(c => !q.some(x => x.id === c.id))])
        if (!page.next && s.vi === list.length - 1) { s.done = true; setEnded(true) }
        else if (fresh.length) break
      }
    } catch (e) { setErr(errText(e)) } finally { s.loading = false }
  }, [list, scope, agent])

  // Toujours quelques commentaires d'avance.
  useEffect(() => { if (videos.data && queue.length - pos < 4) loadMore() }, [pos, queue.length, videos.data, loadMore])

  const cur = queue[pos] as Comment | undefined
  const curVideo = cur ? list.find(v => v.platform === cur.platform && v.account_id === cur.account_id && v.media_id === cur.media_id) : undefined
  const curChanged = useChanged(cur?.id)
  if (curChanged) setReply({ id: 0, n: 0 })
  const next = () => { setDx(0); setPos(p => p + 1) }
  const read = () => {
    if (!cur || !canEdit) return
    const c = cur
    setFate(f => ({ ...f, [c.id]: 'read' })); next()
    commentAction(orgOf(c.platform, c.account_id), c.id, 'ignore').then(() => { refreshUnread(); onRead?.() })
      .catch(e => { setErr(errText(e)); setFate(f => Object.fromEntries(Object.entries(f).filter(([k]) => k !== String(c.id)))) })
  }
  const skip = () => { if (cur) { setFate(f => ({ ...f, [cur.id]: 'skipped' })); next() } }
  const back = () => { setDx(0); setPos(p => Math.max(0, p - 1)) }

  // Raccourcis : L ou → = lu, S = passer, R = répondre, ← = précédent (jamais pendant la saisie).
  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  const handleKey = (e: KeyboardEvent) => {
    const el = e.target as HTMLElement | null
    if (e.altKey || e.ctrlKey || e.metaKey || (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)))) return
    if (document.querySelector('.sheet-back')) return      // fenêtre ouverte par-dessus (« Étiquettes… », confirmation)
    const k = e.key.toLowerCase()
    if (k === 'l' || e.key === 'ArrowRight') { e.preventDefault(); read() }
    else if (k === 's') { e.preventDefault(); skip() }
    else if (k === 'r') { if (cur) { e.preventDefault(); const id = cur.id; setReply(r => ({ id, n: r.n + 1 })) } }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); back() }
  }
  useLayoutEffect(() => { keys.current = handleKey })
  useEffect(() => {
    const on = (e: KeyboardEvent) => keys.current(e)
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [])

  // Glisser (doigt, stylet) : à gauche = lu, à droite = passer ; seuil 80 px.
  const start = useRef<{ x: number; y: number; id: number } | null>(null)
  const onDown = (e: ReactPointerEvent) => {
    // Une fenêtre ouverte depuis la carte (« Étiquettes… », rendue hors de la carte) remonte ses événements jusqu'ici :
    // on ne glisse que depuis la carte elle-même.
    if (!e.currentTarget.contains(e.target as Node)) return
    if (e.pointerType === 'mouse' || (e.target as HTMLElement).closest('button, a, textarea, input, select, form')) return
    start.current = { x: e.clientX, y: e.clientY, id: e.pointerId }
  }
  const onMove = (e: ReactPointerEvent) => {
    const s = start.current
    if (!s || s.id !== e.pointerId) return
    const x = e.clientX - s.x, y = e.clientY - s.y
    if (Math.abs(y) > Math.abs(x) && Math.abs(x) < 12) return        // défilement vertical
    setDx(x)
  }
  const onUp = () => {
    if (!start.current) return
    start.current = null
    if (dx < -80 && canEdit) read()
    else if (dx > 80) skip()
    else setDx(0)
  }

  if (videos.error) return <Msg kind="err">{videos.error}</Msg>
  if (!videos.data) return <Skeleton h={220} />
  const loading = !ended
  const handled = Object.values(fate).filter(f => f !== 'skipped').length
  if (!cur) {
    if (loading) return <Skeleton h={220} />
    return (
      <Empty title={t('Tout est lu')} icon="check">
        {queue.length ? t('{n} commentaire(s) traité(s) dans cette session.', { n: handled }) : t('Aucun commentaire à traiter sur les comptes affichés.')}
        {queue.length > 0 && <div style={{ marginTop: 12 }}><button type="button" className="btn btn-sm" onClick={() => videos.reload()}>{t('Recommencer')}</button></div>}
      </Empty>
    )
  }
  const tilt = Math.max(-1, Math.min(1, dx / 160))
  return (
    <div className="one col">
      <div className="one-top">
        <span className="one-count" aria-live="polite">{t('{i} / {n}', { i: pos + 1, n: Math.max(total, queue.length) })}</span>
        <div className="one-bar" aria-hidden="true"><span style={{ width: `${Math.min(100, Math.round(100 * pos / Math.max(1, total)))}%` }} /></div>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {curVideo && <div className="one-video"><VideoLine v={curVideo} /><span className="tiny muted" style={{ flex: 'none' }}>{t('{n} à traiter', { n: curVideo.new })}</span></div>}
      <div className={`one-card card card-flush${dx < -80 ? ' is-read' : dx > 80 ? ' is-skip' : ''}`}
           style={{ transform: dx ? `translateX(${dx}px) rotate(${tilt * 3}deg)` : undefined, transition: dx ? 'none' : undefined }}
           onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}>
        <CommentCard key={cur.id} c={cur} canEdit={canEdit} noRead openReply={reply.id === cur.id ? reply.n : 0}
                     onChanged={n => {
                       if (n && n.status !== 'new') { setFate(f => ({ ...f, [cur.id]: 'replied' })); onRead?.(); next() }
                       else if (n) setQueue(q => q.map(x => (x.id === n.id ? n : x)))      // étiquettes changées : la carte se met à jour
                     }} />
      </div>
      <div className="one-actions">
        <button type="button" className="btn" disabled={pos === 0} onClick={back} aria-label={t('Précédent')} title={t('Précédent (←)')}><Icon name="left" /></button>
        <button type="button" className="btn grow" onClick={skip} title={t('Passer (S)')}>{t('Passer')}</button>
        <button type="button" className="btn btn-primary grow" disabled={!canEdit} onClick={read} title={t('Lu (L ou →)')}><Icon name="check" />{t('Lu → suivant')}</button>
      </div>
      <p className="tiny muted one-help">{t('Clavier : L ou → lu, S passer, R répondre, ← précédent. Sur téléphone : glissez à gauche pour « Lu », à droite pour passer.')}</p>
    </div>
  )
}
