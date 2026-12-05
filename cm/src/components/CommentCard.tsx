// Un commentaire (page Commentaires, fiche vidéo). Sobre : avatar, @pseudo, plateforme et heure,
// le texte ; actions visibles (Répondre, Réponse privée sur Instagram et Facebook, « Lu »), le reste dans « … ».
// La réponse s'ouvre sous le commentaire ; envoyée, elle s'affiche en bulle « Vous ».
// Étiquettes (docs/CM_FLAGS.md) : leurs puces sous le texte et « Étiquettes… » dans « … » (components/Flags.tsx).
// Deux statuts : « Traité interface » (`status` : Lu, Répondu… changé par une personne ou par cm) et « Traité MCP »
// (`agent` : un agent du jeton de service ou du MCP l'a traité), affiché en petite mention. État du mot-clé (`keyword`).
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, commentAction, getCommentThread, PLATFORM_LABEL, refreshUnread, type Comment } from '../api'
import { can, cmPlatform, commentUrl } from '../platforms'
import { PlatformLogo } from './PlatformLogo'
import { fmtAgo, fmtDateTime, fmtDayTime } from '../format'
import { useSession } from '../session'
import { Icon, Msg } from './ui'
import { confirmDialog } from './confirm'
import { FlagChips, FlagDialog, useFlagsOn } from './Flags'
import { agentText, keywordStateText } from './keyword-text'
import { keepListFields } from './comment-merge'
import { t } from '../i18n'

const TINTS = [['#DBEAFE', '#1E3A8A'], ['#FFEDD5', '#9A3412'], ['#DCFCE7', '#166534'], ['#F3E8FF', '#6B21A8'], ['#FCE7F3', '#9D174D']]
function tint(name: string | null) {
  let h = 0
  for (const ch of name || '?') h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return TINTS[h % TINTS.length]
}
const errText = (e: unknown) => (e as ApiError)?.data?.message || (e as Error)?.message || t('Erreur')
const STATUS_LABEL: Record<string, string> = { replied: 'Répondu', contacted: 'Contacté', hidden: 'Masqué', ignored: 'Lu' }

export function MoreMenu({ items }: { items: { label: string; onClick?: () => void; href?: string; danger?: boolean }[] }) {
  const [open, setOpen] = useState(false)
  const [up, setUp] = useState(false)   // trop près du bas de l'écran : le menu s'ouvre vers le haut
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open])
  if (!items.length) return null
  return (
    <div ref={box} style={{ position: 'relative' }}>
      <button type="button" className="btn btn-ghost icon-btn" aria-label={t('Plus d’actions')} aria-haspopup="menu" aria-expanded={open}
        onClick={() => { const r = box.current?.getBoundingClientRect(); setUp(!!r && window.innerHeight - r.bottom < 60 + items.length * 48); setOpen(o => !o) }}>
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>
      </button>
      {open && (
        <div className="menu-pop" role="menu" style={{ right: 0, left: 'auto', minWidth: 220, ...(up ? { top: 'auto', bottom: 'calc(100% + 8px)' } : {}) }}>
          {items.map(it => it.href
            ? <a key={it.label} className="menu-item" role="menuitem" href={it.href} target="_blank" rel="noreferrer" onClick={() => setOpen(false)}>{it.label}</a>
            : <button key={it.label} type="button" className="menu-item" role="menuitem" style={it.danger ? { color: 'var(--danger, #B91C1C)' } : undefined}
                      onClick={() => { setOpen(false); it.onClick?.() }}>{it.label}</button>)}
        </div>
      )}
    </div>
  )
}

/** Contexte d'un commentaire dans le fil : le compte (en entier) et le lien vers le commentaire chez la plateforme
 *  (son app si elle est installée), puis la vidéo dessous (lien vers sa fiche). */
function Context({ c }: { c: Comment }) {
  const url = commentUrl(c)
  const video = (
    <>
      {c.video_thumb ? <img className="cctx-thumb" src={c.video_thumb} alt="" loading="lazy" referrerPolicy="no-referrer" /> : null}
      <span className="ellipsis">{c.video_title || t('Vidéo')}</span>
    </>
  )
  return (
    <div className="cctx">
      <div className="cctx-acc">
        <PlatformLogo platform={c.platform} size={14} />
        <span className="strong cctx-name">{c.account_name || PLATFORM_LABEL[c.platform]}</span>
        {url && <a className="cctx-open" href={url} target="_blank" rel="noreferrer"
                   title={t('Voir le commentaire sur {platform}', { platform: PLATFORM_LABEL[c.platform] })}>{t('Voir')}<Icon name="external" size={13} /></a>}
      </div>
      {c.video_id ? <Link className="cctx-video" to={`/videos/${c.video_id}`}>{video}</Link> : <span className="cctx-video">{video}</span>}
    </div>
  )
}

/** Fil d'une réponse : les messages précédents, chargés à la demande. */
function Thread({ c }: { c: Comment }) {
  const { orgOf } = useSession()
  const [items, setItems] = useState<Comment[] | null>(null)
  const [open, setOpen] = useState(false)
  const [err, setErr] = useState('')
  const toggle = () => {
    setOpen(o => !o)
    if (!items) getCommentThread(orgOf(c.platform, c.account_id), c.id).then(setItems).catch(e => setErr(errText(e)))
  }
  const before = (items || []).filter(x => x.id !== c.id && (!c.published_at || !x.published_at || x.published_at <= c.published_at))
  return (
    <div className="cthread">
      <button type="button" className="linkbtn muted" aria-expanded={open} onClick={toggle}>{open ? t('Masquer la conversation') : t('Voir la conversation')}</button>
      {open && err && <Msg kind="err">{err}</Msg>}
      {open && items && (before.length
        ? <ol className="cthread-list">{before.map(x => (
            <li key={x.id}><b>{x.author ? `@${x.author}` : t('Anonyme')}</b> <span className="tiny muted">{fmtAgo(x.published_at)}</span><p>{x.text}</p>
              {x.reply_text ? <p className="cthread-me"><b>{t('Vous')}</b> {x.reply_text}</p> : null}</li>))}</ol>
        : <p className="tiny muted" style={{ margin: 0 }}>{t('Le commentaire d’origine n’a pas encore été relu.')}</p>)}
    </div>
  )
}

export function CommentCard({ c, onChanged, canEdit, template, missingRefs, feed, noRead, openReply }:
  { c: Comment; onChanged: (c: Comment | null) => void; canEdit: boolean; template?: string
    /** Liste « À contacter » : références sans valeur pour cette publication (rien à copier ni à envoyer). */
    missingRefs?: string[]
    /** Fil de la page Commentaires : affiche plateforme, compte et vidéo, et la conversation d'une réponse. */
    feed?: boolean
    /** Tri « Un par un » : « Lu » est un gros bouton à part, pas sur la carte. */
    noRead?: boolean
    /** Change de valeur → ouvre la zone de réponse (raccourci R du tri « Un par un »). */
    openReply?: number }) {
  const { orgOf } = useSession()
  const org = orgOf(c.platform, c.account_id)
  // Réponse d'une action : sans état du mot-clé, références ni message de « À contacter » (repris de la carte).
  const changed = (n: Comment | null) => onChanged(n && keepListFields(c, n))
  const [mode, setMode] = useState<'reply' | 'private' | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  const [flagging, setFlagging] = useState(false)
  const flagsOn = useFlagsOn()
  const keyword = template !== undefined
  const blocked = !!missingRefs?.length
  // « À contacter » : le serveur n'a pas de message à envoyer sans référence manquante → trop long une fois rempli.
  const tooLong = keyword && c.message === null && !blocked
  const personal = blocked ? '' : (template || '').replaceAll('{pseudo}', c.author ? `@${c.author}` : '')
  const canPrivate = c.can_private_reply ?? (can(c.platform, 'privateReply') && !c.private_replied_at)
  // Sans commentaires par l'API (TikTok) : ni masquer ni répondre ici, un lien pour répondre dans l'app. Plateforme
  // inconnue (absente du registre) : traitée comme lisible, comme l'ancien code (`platform !== 'tiktok'`).
  const readable = can(c.platform, 'comments', true), inApp = cmPlatform(c.platform)?.replyInApp
  const [bg, fg] = tint(c.author)
  const run = async (fn: () => Promise<Comment>) => {
    setBusy(true); setErr('')
    try { changed(await fn()); setMode(null); setText(''); refreshUnread() } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  useEffect(() => { if (openReply && readable && canEdit && c.status !== 'replied') { setMode('reply'); setText('') } }, [openReply]) // eslint-disable-line react-hooks/exhaustive-deps -- ouvre la réponse à chaque R (openReply compte les appuis) ; readable, canEdit et le statut sont lus à ce moment
  const copy = async () => {
    try { await navigator.clipboard.writeText(personal); setCopied(true); window.setTimeout(() => setCopied(false), 1500) }
    catch { setErr(t('Copie impossible : sélectionnez le message à la main.')) }
  }
  const more = [
    ...(flagsOn && !c.own && readable ? [{ label: t('Étiquettes…'), onClick: () => setFlagging(true) }] : []),
    ...(c.status === 'new' && readable ? [{ label: t('Masquer le commentaire'), danger: true, onClick: async () => { if (await confirmDialog({ message: t('Masquer ce commentaire pour tout le monde ?'), confirmLabel: t('Masquer'), danger: true })) run(() => commentAction(org, c.id, 'hide')) } }] : []),
    ...(c.status === 'new' && keyword ? [{ label: t('Marquer comme contacté'), onClick: () => run(() => commentAction(org, c.id, 'contacted')) }] : []),
    ...(c.status !== 'new' ? [{ label: t('Remettre à traiter'), onClick: () => run(() => commentAction(org, c.id, 'reopen')) }] : []),
    ...(c.profile_url ? [{ label: t('Ouvrir le profil'), href: c.profile_url }] : []),
  ]
  return (
    <article className="ccard">
      <span className="ccard-av" aria-hidden="true" style={{ background: bg, color: fg }}>{(c.author || '?').replace('@', '').slice(0, 1).toUpperCase()}</span>
      <div className="ccard-body">
        {feed && <Context c={c} />}
        <div className="ccard-head">
          {c.profile_url ? <a className="strong" href={c.profile_url} target="_blank" rel="noreferrer">@{c.author}</a> : <span className="strong">{c.author || t('Anonyme')}</span>}
          <span className="muted">{feed ? '' : `${PLATFORM_LABEL[c.platform]} · `}<time dateTime={c.published_at || undefined} title={c.published_at ? fmtAgo(c.published_at) : undefined}>{fmtDayTime(c.published_at)}</time>{c.count && c.count > 1 ? ` · ${t('{n} commentaires', { n: c.count })}` : ''}</span>
        </div>
        {feed && c.parent_id && <span className="tiny muted">{t('Réponse à un commentaire')}</span>}
        <p className="ccard-text">{c.text}</p>
        {flagsOn && <FlagChips c={c} org={org} canEdit={canEdit} onChanged={changed} />}
        {feed && c.parent_id && <Thread c={c} />}
        {c.reply_text && <div className="ccard-reply"><b>{t('Vous')}</b><span>{c.reply_text}</span></div>}
        {c.status !== 'new' && STATUS_LABEL[c.status] && !c.pending && <span className="tiny" style={{ color: 'var(--ok, #166534)' }}>{t(STATUS_LABEL[c.status])}</span>}
        {c.pending && <span className="tiny muted">{t('Envoi en cours par la routine…')}</span>}
        {c.agent && (
          <span className="tiny muted ccard-agent" title={[fmtDateTime(c.agent.processed_at), c.agent.note].filter(Boolean).join(' · ')}>{agentText(c.agent)}</span>
        )}
        {c.keyword && !keyword && <span className="tiny muted">{t('Mot-clé : {state}', { state: keywordStateText(c.keyword.state) })}</span>}
        {blocked && <span className="tiny" style={{ color: 'var(--warn)' }}>{t('Rien à envoyer : la publication n’a pas de valeur pour {keys}.', { keys: missingRefs!.map(k => `{${k}}`).join(', ') })}</span>}
        {tooLong && <span className="tiny" style={{ color: 'var(--warn)' }}>{t('Rien à envoyer : message trop long une fois rempli.')}</span>}
        {c.error && <Msg kind="err">{c.error}</Msg>}
        {err && <Msg kind="err">{err}</Msg>}
        {canEdit && !c.pending && (
          <div className="ccard-actions">
            {readable && c.status !== 'replied' && !keyword &&
              <button type="button" className="linkbtn" aria-expanded={mode === 'reply'} onClick={() => { setMode(mode === 'reply' ? null : 'reply'); setText('') }}>{t('Répondre')}</button>}
            {canPrivate && c.status !== 'contacted' &&
              <button type="button" className={keyword ? 'linkbtn' : 'linkbtn muted'} aria-expanded={mode === 'private'} onClick={() => { setMode(mode === 'private' ? null : 'private'); setText(personal) }}>{t('Réponse privée')}</button>}
            {inApp && c.video_url && <a className="linkbtn muted" href={c.video_url} target="_blank" rel="noreferrer">{inApp()}</a>}
            {keyword && <button type="button" className="linkbtn muted" onClick={copy} disabled={blocked || !personal}>{copied ? t('Copié ✓') : t('Copier le message')}</button>}
            {keyword && c.dm_url && <a className="linkbtn muted" href={c.dm_url} target="_blank" rel="noreferrer">{t('Écrire sur Instagram')}</a>}
            <span className="grow" />
            {c.status === 'new' && !keyword && !noRead &&
              <button type="button" className="linkbtn ccard-read" disabled={busy} onClick={() => run(() => commentAction(org, c.id, 'ignore'))}
                      aria-label={t('Marquer comme lu')} title={t('Marquer comme lu')}><Icon name="check" size={15} />{t('Lu')}</button>}
            <MoreMenu items={more} />
          </div>
        )}
        {mode && (
          <form className="col" style={{ gap: 8 }} onSubmit={e => { e.preventDefault(); run(() => commentAction(org, c.id, mode === 'reply' ? 'reply' : 'private-reply', text.trim())) }}>
            <label className="sr-only" htmlFor={`r${c.id}`}>{mode === 'reply' ? t('Votre réponse') : t('Message privé')}</label>
            <textarea id={`r${c.id}`} className="input" rows={3} value={text} onChange={e => setText(e.target.value)} maxLength={2200} autoFocus
                      placeholder={mode === 'reply' ? t('Votre réponse à @{author}', { author: c.author || '' }) : t('Message privé (une fois, dans les 7 jours)')} />
            <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end' }}>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(null)}>{t('Annuler')}</button>
              <button className="btn btn-primary btn-sm" disabled={busy || !text.trim()}>{mode === 'reply' ? t('Publier') : t('Envoyer en privé')}</button>
            </div>
          </form>
        )}
        {flagging && <FlagDialog c={c} org={org} onClose={() => setFlagging(false)} onChanged={changed} />}
      </div>
    </article>
  )
}

/** Commentaires d'une vidéo comme sur Instagram : chaque commentaire, puis ses réponses repliées
 *  (« Voir les 3 réponses »). Les réponses sans commentaire d'origine connu restent à leur place. */
export function CommentThreads({ items, canEdit, onChanged }: { items: Comment[]; canEdit: boolean; onChanged: (id: number, c: Comment | null) => void }) {
  const ids = new Set(items.map(c => c.external_id))
  const replies = new Map<string, Comment[]>()
  for (const c of items) if (c.parent_id && ids.has(c.parent_id)) replies.set(c.parent_id, [...(replies.get(c.parent_id) || []), c])
  const tops = items.filter(c => !c.parent_id || !ids.has(c.parent_id))
  return (
    <div className="cfeed">
      {tops.map(c => <ThreadItem key={c.id} c={c} replies={(replies.get(c.external_id) || []).slice().sort((a, b) => (a.published_at || '').localeCompare(b.published_at || ''))}
        canEdit={canEdit} onChanged={onChanged} />)}
    </div>
  )
}

function ThreadItem({ c, replies, canEdit, onChanged }: { c: Comment; replies: Comment[]; canEdit: boolean; onChanged: (id: number, c: Comment | null) => void }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <CommentCard c={c} canEdit={canEdit} onChanged={n => onChanged(c.id, n)} />
      {replies.length > 0 && (
        <div className="creplies">
          <button type="button" className="linkbtn muted" style={{ padding: '0 12px 10px', minHeight: 32 }} aria-expanded={open} onClick={() => setOpen(o => !o)}>
            {open ? t('Masquer les réponses') : replies.length > 1 ? t('Voir les {n} réponses', { n: replies.length }) : t('Voir la réponse')}
          </button>
          {open && replies.map(r => <CommentCard key={r.id} c={r} canEdit={canEdit} onChanged={n => onChanged(r.id, n)} />)}
        </div>
      )}
    </>
  )
}

/** Regroupe une liste de commentaires par vidéo (en gardant l'ordre). */
export function byVideo(items: Comment[]) {
  const groups: { key: string; title: string | null; thumb: string | null; videoId: number | null; url: string | null; items: Comment[] }[] = []
  const at = new Map<string, number>()
  for (const c of items) {
    const key = `${c.platform}:${c.account_id}:${c.media_id || '?'}`
    let i = at.get(key)
    if (i === undefined) {
      i = groups.length; at.set(key, i)
      groups.push({ key, title: c.video_title, thumb: c.video_thumb || null, videoId: c.video_id ?? null, url: c.video_url, items: [] })
    }
    groups[i].items.push(c)
  }
  return groups
}
