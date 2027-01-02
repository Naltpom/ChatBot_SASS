// Fiche d'une publication, ouverte depuis le planning ou depuis Brouillons : aperçu adapté à sa nature, un seul bouton
// Télécharger discret, titre et textes communs, puis une carte par plateforme ; un brouillon garde la même fiche, avec
// la mention « Brouillon », ses comptes mis de côté, son heure prévue, « Programmer » et « Supprimer » à la place de
// leurs cartes ; ses autres comptes gardent leur carte sous la barre. Fichier retiré du stockage : mention « Média
// supprimé », couverture et légende gardées, redépôt d'une vidéo. Compte dont la publication est mise en attente par
// cm (réseau fermé, compte déconnecté) : son motif sous le titre.
// Téléphone : aperçu en tête sur toute la largeur ; fiche large : aperçu à gauche, détails à droite.
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { PLATFORM_LABEL, type Asset, type CalendarItem, type Group, type Post } from '../../../lib/api'
import { getAsset, getPost, reuploadVideo } from '../api'
import { isTextLayout, mediaAvailable, previewLayout, previewRatio } from '../../../core/socle/post-preview.ts'
import { showTrialCompare, shownVersion, versionLabel } from '../../../core/apps/content/composer/trial-compare.ts'
import { fetchedKind, mediaPreview } from '../../../core/socle/planning-actions.ts'
import { pausedReason, pausedRights } from '../../../core/socle/networks.ts'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { GroupAvatar } from '../../../ui/GroupAvatar'
import { Icon, Msg, Sheet } from '../../../ui/ui'
import { askRotation, depositError } from '../../espace/settings'
import { fmtDateTime, fmtDuration } from '../../../lib/format'
import { useNow } from '../../../lib/hooks'
import { useRole } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { HASHTAG, isTrialItem, PlatformCard, PostTitle, ReferencesBox, RightsBox, shortTitle, stateOf, type Group_ } from './PlanningParts'
import { PostDownload } from './PostDownload'
import { PostLightbox, type LightboxSlide } from './PostLightbox'
import { PostPreview } from './PostPreview'
import { draftTargets, heldTargetCards, removedView, sheetPostId } from './post-preview-logic.ts'
import { EditingProvider } from './publication-editing'
import { PublicationNav } from './PublicationNav'
import type { SheetNav } from './publication-nav.ts'
import { ScheduleDraftSheet } from './ScheduleDraftSheet'
import { TrialCompare, useTrialComparison, useVersionMedia } from './TrialCompare'
import './post-preview.css'

type VideoItem = Extract<CalendarItem, { kind: 'video' }>
/** Brouillon ouvert depuis Brouillons : `onScheduled` reçoit « Programmée pour le … » ; `onDelete` demande
 *  confirmation et rend vrai si le brouillon est supprimé. */
export interface DraftActions { canEdit: boolean; onScheduled: (msg: string) => void; onDelete: () => Promise<boolean> }

/** Publication relevée hors Chapote (aucune publication derrière) : sa miniature ouvre la plateforme. */
function ExternalPreview({ video, platform, text }: { video: VideoItem | undefined; platform: CalendarItem['platform'] | undefined; text: string | null }) {
  const look = mediaPreview({ kind: fetchedKind(video), platform, thumb: video?.thumbnail_url, text })
  const open = () => { if (video?.url) window.open(video.url, '_blank', 'noopener') }
  if (look.look === 'text') return <article className="pv-post"><p className="pv-text pv-clamp">{look.excerpt}</p></article>
  const ratio = look.look === 'video' ? 9 / 16 : 1
  const inner = look.look !== 'logo' && video?.thumbnail_url
    ? <img src={video.thumbnail_url} alt="" fetchPriority="high" />
    : platform && <span className="pv-audio-icon"><PlatformLogo platform={platform} size={36} /></span>
  return (
    <div className="pv-frame" style={{ '--pv-ratio': ratio } as CSSProperties}>
      {video?.url
        ? <button type="button" className="pv-cover" onClick={open} aria-label={t('Voir sur {platform}', { platform: PLATFORM_LABEL[video.platform] })}>{inner}</button>
        : <div className="pv-cover" aria-hidden="true">{inner}</div>}
    </div>
  )
}

/** En-tête d'un brouillon : comptes qui attendent d'être programmés, heure prévue, Programmer et Supprimer. */
function DraftBar({ post, actions, onSchedule }: { post: Post; actions: DraftActions; onSchedule: () => void }) {
  const now = useNow(30_000)
  const drafts = draftTargets(post)
  const first = drafts.map(x => x.scheduled_at).sort()[0]
  const past = first ? new Date(first).getTime() < now : false
  return (
    <section className="col" style={{ gap: 10 }} aria-label={t('Brouillon')}>
      <div className="row" style={{ gap: 4 }}>
        {drafts.map(x => <span key={x.id} className="ptag"><PlatformLogo platform={x.platform} size={14} /><span>{x.account_name}</span></span>)}
        {!drafts.length && post.targets.every(x => x.status === 'CANCELLED') && <span className="tiny status-warn">{t('Aucun compte')}</span>}
      </div>
      {first && <span className="small muted"><Icon name="clock" size={13} /> {past ? t('Prévue le {when} (passé)', { when: fmtDateTime(first) }) : t('Prévue le {when}', { when: fmtDateTime(first) })}</span>}
      {actions.canEdit && (
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn btn-primary btn-sm" onClick={onSchedule}><Icon name="clock" size={16} />{t('Programmer')}</button>
          <button type="button" className="btn btn-sm btn-ghost btn-danger" onClick={actions.onDelete}><Icon name="trash" size={16} />{t('Supprimer')}</button>
        </div>
      )}
    </section>
  )
}

/** Fichier retiré du stockage : mention, date, et redépôt d'une vidéo (le serveur ne reprend qu'une vidéo ; sinon le
 *  motif seul). */
function RemovedBox({ post, onSaved }: { post: Post; onSaved: (p: Post) => void }) {
  const { canEdit } = useRole()
  const [progress, setProgress] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const v = removedView(post, canEdit)
  if (!v) return null
  const upload = async (f: File | null | undefined) => {
    if (!f) return
    setErr(''); setProgress(0)
    try { onSaved(await reuploadVideo(post.id, f, askRotation, setProgress)) } catch (e) { setErr(depositError(e)) } finally { setProgress(null) }
  }
  return (
    <section className="msg msg-warn col" style={{ gap: 6 }} aria-labelledby="pub-removed">
      <b id="pub-removed">{t(v.label)}</b>
      {v.at && <span className="tiny muted">{t('Retiré le {date}', { date: fmtDateTime(v.at) })}</span>}
      <span className="small">{t(v.detail)}</span>
      {v.canReupload
        ? <label className="linkbtn" style={{ alignSelf: 'flex-start', minHeight: 32 }}>
            {progress != null ? t('Envoi… {pct} %', { pct: Math.round(progress * 100) }) : t(v.reupload)}
            <input type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" className="sr-only" disabled={progress != null}
                   onChange={e => upload(e.target.files?.[0])} />
          </label>
        : <span className="small">{t(v.blocked.retry)}</span>}
      {progress != null && <div className="progress"><span style={{ width: `${Math.round(progress * 100)}%` }} /></div>}
      {err && <Msg kind="err">{err}</Msg>}
    </section>
  )
}

/** Comptes dont la publication est annulée ou mise en pause par cm, avec son motif (reprise possible avant son heure). */
function PausedTargets({ post }: { post: Post }) {
  const now = useNow(60_000)
  const list = post.targets.flatMap(x => {
    const rights = pausedRights(x, post.kind)
    const why = rights ? t(rights.text, { network: rights.network, nature: rights.nature ? t(rights.nature) : '' }) : pausedReason(x, now)
    return why ? [{ x, why }] : []
  })
  if (!list.length) return null
  return (
    <ul className="msg msg-warn col pub-paused" aria-label={t('Publications en attente')}>
      {list.map(({ x, why }) => (
        <li key={x.id} className="row-nw small" style={{ gap: 8, alignItems: 'flex-start' }}>
          <PlatformLogo platform={x.platform} size={16} />
          <span><b>{x.account_name || PLATFORM_LABEL[x.platform]}</b> · {t(why)}</span>
        </li>
      ))}
    </ul>
  )
}

interface BodyProps {
  /** Planning : la ligne ouverte ; Brouillons : `draft` avec la publication. */
  g?: Group_; draft?: DraftActions & { post: Post }
  group: Group | null; onChanged: () => void
}

/** `nav` : fiche ouverte depuis le planning, qui passe à la publication voisine sans se fermer ; le contenu est remonté
 *  à chaque passage (état d'une ouverture neuve), la feuille et ses flèches restent. */
export function PublicationSheet({ nav, onClose, ...body }: BodyProps & { nav?: SheetNav; onClose: () => void }) {
  return (
    <Sheet title={<span className="sr-only">{body.draft ? t('Brouillon') : t('Publication')}</span>} onClose={onClose} className="pub-sheet">
      <EditingProvider>
        {nav && nav.total > 1 && <PublicationNav nav={nav} />}
        <PublicationBody key={`${nav?.index ?? 0}:${body.g?.key ?? ''}`} {...body} />
      </EditingProvider>
    </Sheet>
  )
}

function PublicationBody({ g, draft, group, onChanged }: BodyProps) {
  const { canEdit } = useRole()
  const items = g?.items ?? []
  const postId = draft?.post.id ?? sheetPostId(items, g?.key)
  const [post, setPost] = useState<Post | null>(draft?.post ?? null)
  const [asset, setAsset] = useState<Asset | null>(null)
  const [openKey, setOpenKey] = useState<string | null>(() => {
    const f = items.find(i => stateOf(i) === 'failed') || (items.length === 1 ? items[0] : null)
    return f ? `${f.kind}-${f.id}` : null
  })
  const [more, setMore] = useState(false)
  const [thumb, setThumb] = useState<{ id: number; ok: boolean } | null>(null)
  const [lightbox, setLightbox] = useState<{ slides: LightboxSlide[]; start: number } | null>(null)
  const [scheduling, setScheduling] = useState(false)
  const [unreadable, setUnreadable] = useState(false)
  const [picked, setPicked] = useState<number | null>(null)
  const aside = useRef<HTMLDivElement>(null)
  const trialData = useTrialComparison(g ? postId : undefined)
  const versions = showTrialCompare(trialData) && trialData ? trialData.versions : []
  const shownId = shownVersion(versions, picked, postId ?? null)
  const shownTrial = versions.find(v => v.post_id === shownId)
  const otherId = shownId != null && shownId !== postId ? shownId : null
  const { media: other, retry: retryOther } = useVersionMedia(otherId)
  const pickVersion = (id: number) => {
    if (id === shownId) retryOther()
    setPicked(id)
    aside.current?.scrollIntoView({ block: 'nearest' })
  }
  useEffect(() => {
    if (!postId) return
    getPost(postId).then(p => {
      setPost(p)
      if (p.asset_id) getAsset(p.org_id ?? null, p.asset_id).then(setAsset).catch(() => {})
    }).catch(() => setUnreadable(true))
  }, [postId])
  const video = items.find(i => i.kind === 'video') as VideoItem | undefined
  // Reels d'essai Instagram : version 1 = la publication d'origine, puis ses variantes (chacune sa vidéo/miniature).
  const trials = items.filter(isTrialItem)
    .sort((a, b) => Number((a as { variant_of?: number | null }).variant_of != null) - Number((b as { variant_of?: number | null }).variant_of != null)
      || ((a as { post_id: number }).post_id - (b as { post_id: number }).post_id))
  const common = post?.caption || video?.title || ''
  const title = shortTitle(post?.title || g?.title) || t('Sans titre')
  const tags = [...new Set(common.match(HASHTAG) || [])]
  const body = common.replaceAll(HASHTAG, '').replaceAll(/\n{3,}/g, '\n\n').trim()
  // Nature : la publication relue (sans `kind` : vidéo), sinon le calendrier, sinon la vidéo relevée hors Chapote.
  const kinded = items.find(i => i.post_kind)
  const kind = post ? (post.kind ?? 'video') : (kinded?.post_kind ?? fetchedKind(video) ?? null)
  const itemCount = post?.item_count ?? kinded?.item_count ?? null
  const layout = previewLayout(kind, { hasMedia: post ? mediaAvailable(post) : true, mime: post?.mime_type, itemCount })
  const badgeKey = mediaPreview({ kind, platform: items[0]?.platform, itemCount }).badge
  const badge = badgeKey ? t(badgeKey, { n: itemCount ?? '' }) : ''
  const duration = post?.duration_sec ?? video?.duration_sec ?? null
  const live = post?.targets.find(x => x.status !== 'CANCELLED') ?? post?.targets[0]
  const account = live ? { platform: live.platform, name: live.account_name } : null
  const fiche = items.find(i => i.kind === 'video')
  const textOnly = isTextLayout(layout)
  const cards = g ? items : draft && post ? heldTargetCards(post, title) : []
  // Aperçu, miniature et Télécharger suivent la version choisie ; le reste de la fiche, la publication ouverte.
  const shown = otherId == null ? (post ? { post, asset } : null) : other && other !== 'failed' ? other : null
  const shownLayout = shown && otherId != null
    ? previewLayout(shown.post.kind ?? 'video', { hasMedia: mediaAvailable(shown.post), mime: shown.post.mime_type, itemCount: shown.post.item_count ?? null })
    : layout
  const thumbOk = shown && thumb?.id === shown.post.id ? thumb.ok : undefined
  const shownAccount = otherId != null && shownTrial ? { platform: 'instagram' as const, name: shownTrial.account_name } : account
  const platformThumb = otherId == null ? video?.thumbnail_url : shownTrial?.thumbnail_url
  // Publication relue après une action sur une carte : cartes d'un brouillon, vidéo remplacée, miniature changée.
  const cardChanged = () => {
    if (postId) getPost(postId).then(setPost).catch(() => {})
    onChanged()
  }
  return (
    <>
      <div className="pub" style={group ? { ['--gcolor' as string]: `var(--g-${group.color || 'slate'})` } : undefined}>
        {group && <span className="pub-stripe" aria-hidden="true" />}
        <div className="pub-layout">
          <div className="pub-aside" ref={aside}>
            {shown ? (
              <PostPreview key={shown.post.id} post={shown.post} layout={shownLayout} title={title} stream={shown.asset?.stream} thumbnail={shown.asset?.thumbnail}
                           platformThumbnail={platformThumb} account={shownAccount} onOpen={(slides, start) => setLightbox({ slides, start })} onThumbnail={ok => setThumb({ id: shown.post.id, ok })} />
            ) : other === 'failed' ? (
              <div className="pv-frame pv-empty" style={{ '--pv-ratio': previewRatio(layout) ?? 1 } as CSSProperties}><p className="pv-missing">{t('Aperçu indisponible')}</p></div>
            ) : otherId != null || (postId && !unreadable) ? (
              <div className={`pv-frame pv-loading${textOnly ? ' pv-loading-text' : ''}`} aria-hidden="true"
                   style={{ '--pv-ratio': previewRatio(layout) ?? 1 } as CSSProperties} />
            ) : (
              <ExternalPreview video={video} platform={items[0]?.platform} text={video?.title || g?.title || null} />
            )}
            {shownTrial && <p className="tiny muted trial-shown-note" aria-live="polite">{t('Version affichée : {version}', { version: versionLabel(shownTrial) })}</p>}
            {shown && <PostDownload key={shown.post.id} post={shown.post} thumbnail={thumbOk} />}
          </div>
          <div className="pub-main">
            <div className="col" style={{ gap: 6, minWidth: 0 }}>
              {group && <span className="row-nw tiny strong" style={{ gap: 6 }}><GroupAvatar group={group} />{group.name}</span>}
              {draft && <span className="chip chip-sm pub-draft-chip">{t('Brouillon')}</span>}
              <PostTitle post={post} title={title} canEdit={canEdit} onSaved={p => { setPost(p); onChanged() }} />
              {g && <span className="small muted">{fmtDateTime(g.at)}{duration && layout === 'video' ? ` · ${fmtDuration(duration)}` : ''}{badge ? ` · ${badge}` : ''}</span>}
              {draft && badge && <span className="small muted">{badge}</span>}
              {fiche && <Link className="linkbtn" to={`/videos/${fiche.id}`}>{t('Fiche vidéo : stats et commentaires')}</Link>}
              {asset?.folder_url && <a className="linkbtn muted" href={asset.folder_url} target="_blank" rel="noreferrer">{t('Dossier Drive')}</a>}
            </div>
            {post && <RemovedBox post={post} onSaved={p => { setPost(p); onChanged() }} />}
            {post && <PausedTargets post={post} />}
            {draft && post && <DraftBar post={post} actions={draft} onSchedule={() => setScheduling(true)} />}
            {g && <TrialCompare data={trialData} shown={shownId} onSelect={pickVersion} />}
            {post && <RightsBox post={post} onSaved={p => { setPost(p); onChanged() }} />}
            {post && <ReferencesBox post={post} onSaved={p => { setPost(p); onChanged() }} />}

            {((!textOnly && body && shortTitle(body) !== title) || tags.length > 0) && (
              <section className="col" style={{ gap: 6 }} aria-labelledby="pub-common">
                <h3 id="pub-common" className="rx-h">{t('Commun à toutes les plateformes')}</h3>
                {!textOnly && body && shortTitle(body) !== title && <p className={`small${more ? '' : ' clamp3'}`} style={{ margin: 0, whiteSpace: 'pre-wrap', color: 'var(--text-2, inherit)' }}>{body}</p>}
                {!textOnly && body.length > 180 && <button type="button" className="linkbtn" style={{ alignSelf: 'flex-start', minHeight: 32 }} onClick={() => setMore(m => !m)}>{more ? t('Voir moins') : t('Voir plus')}</button>}
                {tags.length > 0 && <div className="tags-line" aria-label={t('Hashtags')}>{tags.map(tag => <span key={tag} className="chip chip-sm">{tag}</span>)}</div>}
              </section>
            )}

            {cards.length > 0 && (
              <section className="col" style={{ gap: 10 }} aria-labelledby="pub-plats">
                <h3 id="pub-plats" className="rx-h">{t('Plateformes')}</h3>
                {cards.map(i => {
                  const k = `${i.kind}-${i.id}`
                  const n = trials.indexOf(i)
                  return <PlatformCard key={k} item={i} common={common} open={openKey === k} onToggle={() => setOpenKey(openKey === k ? null : k)} onChanged={cardChanged} targets={post?.targets} post={post} kind={kind}
                    trial={n >= 0 ? { n: n + 1, total: trials.length } : undefined} />
                })}
              </section>
            )}
            {cards.length > 0 && <p className="tiny muted" style={{ margin: 0 }}>{t('Trait plein : publiée · pointillé : programmée · rouge : échec.')}</p>}
          </div>
        </div>
      </div>
      {lightbox && <PostLightbox slides={lightbox.slides} start={lightbox.start} label={title} onClose={() => setLightbox(null)} />}
      {scheduling && post && draft && <ScheduleDraftSheet p={post} onClose={() => setScheduling(false)} onDone={m => { setScheduling(false); draft.onScheduled(m) }} />}
    </>
  )
}
