// Planning : une ligne par publication et les morceaux de sa fiche (PublicationSheet.tsx).
// Ligne : heure, titre court, logos des plateformes (plein = publiée, pointillé = programmée, rouge = échec),
// bordure gauche à la couleur du groupe. Fiche : une carte par plateforme qui se déplie sur place (seulement ce qui
// diffère, ses chiffres, le lien de la publication et ses actions), droits d'auteur et références.
import { useEffect, useId, useRef, useState } from 'react'
import { ApiError, getReferences, PLATFORM_LABEL, type Rights, type CalendarItem, type Group, type Post, type RefKey, type Target } from '../../../lib/api'
import { cancelTarget, fixLink, getPost, markPublished, patchPost, publishNow, publishedByHand, resendDraft, retryTarget, RIGHTS_LABEL, RIGHTS_WARNING, tiktokVideo } from '../api'
import { refChanges, refValueError } from '../../../core/socle/references.ts'
import { isThreadsTextKind } from '../../../core/apps/content/composer/threads-kinds'
import { linkOk, LINK_EXAMPLE, manualTexts } from './manual'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { DateParts } from '../../../ui/DateParts'
import { Icon, Msg, type IconName } from '../../../ui/ui'
import { fromKeyboard, opensMenu } from '../../../ui/action-menu-logic.ts'
import { confirmDialog, type ConfirmOptions } from '../../../ui/confirm'
import { fmtDateTime, fmtTime, num, short, toLocalInput } from '../../../lib/format'
import { useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { can, cmPlatform, isPlatform, platformDef } from '../../../platforms'
import { confirmationOf, planningActions, shownMetrics, type PlanningSubject } from '../../../core/socle/planning-actions.ts'
import { PAUSED_LABEL, pausedRights } from '../../../core/socle/networks.ts'
import { cardKey, hasMenu, kindMarkOf, targetButtons, viewsTitleOf } from './planning-menu.ts'
import { cardBlocked } from './post-preview-logic.ts'
import type { PlanMenu } from './PlanningMenu'
import { useEditOpen } from './publication-editing'
import { ApplyOthers, ThreadsKindEdit, useApplyOthers, YouTubeTargetEdit } from '../composer'

export interface Group_ { key: string; items: CalendarItem[]; at: string; title: string | null }
type State = 'done' | 'planned' | 'failed'
// Brouillon TikTok (INBOX) : reste « à faire » tant qu'il n'est pas publié dans l'app.
const isPlanned = (i: CalendarItem) => i.kind === 'target' && i.status !== 'PUBLISHED'
export const stateOf = (i: CalendarItem): State => (i.kind === 'video' ? 'done' : i.status === 'FAILED' ? 'failed' : isPlanned(i) ? 'planned' : 'done')
const STATE_LABEL: Record<State, string> = { done: 'Publiée', planned: 'Programmée', failed: 'Échec' }

/** Titre lisible : 1re ligne, sans les hashtags de fin, 80 caractères au plus. */
export function shortTitle(t: string | null | undefined): string {
  const first = (t || '').split('\n').map(x => x.trim()).find(Boolean) || ''
  const clean = first.replace(/(\s#[^\s#]+)+\s*$/, '').trim() || first
  return clean.length > 80 ? `${clean.slice(0, 79).trimEnd()}…` : clean
}

/** Couleur du groupe des comptes de la publication (le 1er groupe trouvé). */
export function useGroupOf() {
  const { groups } = useSession()
  return (items: CalendarItem[]): Group | null =>
    groups.find(g => items.some(i => g.accounts.some(a => a.platform === i.platform && a.id === i.account_id))) || null
}

/** Version d'un Reel d'essai Instagram (capacité `trials` : la publication d'origine ou une variante). */
export const isTrialItem = (i: CalendarItem) => i.kind === 'target' && can(i.platform, 'trials') && (i.variant_of != null || !!(i.options as { trial?: unknown } | undefined)?.trial)

/** Nature non vidéo d'une carte : icône de la marque (jamais l'icône vidéo). */
const KIND_ICON: Record<'image' | 'text' | 'carousel' | 'story' | 'audio', IconName> = { image: 'image', text: 'text', carousel: 'layers', story: 'clock', audio: 'mic' }

/** Carte du planning : un bouton (ouvre la fiche) et, si une action est possible, un bouton frère « ⋯ » (visible au
 *  survol et au focus, toujours visible sur écran tactile) ; clic droit, appui long Android et touche Menu / Maj+F10
 *  ouvrent le même menu (PlanningMenu.tsx). */
export function PlanRow({ g, group, onOpen, menu }: { g: Group_; group: Group | null; onOpen: (g: Group_) => void; menu?: PlanMenu }) {
  const states = g.items.map(stateOf)
  const failed = states.filter(s => s === 'failed').length
  const planned = states.every(s => s === 'planned')
  const views = g.items.reduce((s, i) => s + (i.kind === 'video' ? i.views || 0 : 0), 0)
  const title = shortTitle(g.title) || t('Sans titre')
  const risky = g.items.some(i => i.kind === 'target' && (i.rights === 'protected' || i.rights === 'unknown'))
  const trialCount = g.items.filter(isTrialItem).length
  const mark = kindMarkOf(g.items)
  const markText = mark ? t(mark.badge, { n: mark.n ?? '' }) : ''
  const removed = g.items.some(i => i.kind === 'target' && i.media_removed != null)
  const card = useRef<HTMLButtonElement>(null)
  const more = useRef<HTMLButtonElement>(null)
  const withMenu = !!menu && hasMenu(menu.actionsOf(g))
  const expanded = withMenu && menu.openKey === cardKey(g)
  const moreId = `prow-more${useId()}`     // unique dans la page (la clé de groupe ne l'est pas d'un jour à l'autre)
  const openFromButton = (initial: 'first' | 'last') => {
    if (!menu || !more.current) return
    if (expanded) { menu.close(); return }
    menu.open(g, { place: { anchor: more.current }, returnTo: more.current, trigger: more.current, initial })
  }
  const onContextMenu = (e: React.MouseEvent) => {
    if (!menu || !withMenu) return   // rien d'autre qu'« Ouvrir » : menu du navigateur
    e.preventDefault()
    const from = ((e.target as HTMLElement).closest('button') as HTMLElement | null) || card.current
    const kb = fromKeyboard({ clientX: e.clientX, clientY: e.clientY, pointerType: (e.nativeEvent as PointerEvent).pointerType })
    menu.open(g, { place: kb && from ? { anchor: from } : { x: e.clientX, y: e.clientY }, returnTo: from })
  }
  return (
    <div className="prow-wrap" onContextMenu={onContextMenu}>
      <button ref={card} type="button" className={`prow${withMenu ? ' has-more' : ''}`} onClick={() => onOpen(g)}
              style={{ borderLeftColor: group ? `var(--g-${group.color || 'slate'})` : 'var(--border)' }}
              aria-label={`${fmtTime(g.at)}, ${title}${group ? `, ${t('groupe {name}', { name: group.name })}` : ''}${markText ? `, ${markText}` : ''}${removed ? `, ${t('Média supprimé')}` : ''} : ${g.items.map((i, n) => `${PLATFORM_LABEL[i.platform]} ${t(STATE_LABEL[states[n]]).toLowerCase()}`).join(', ')}`}>
        <span className="prow-time">{fmtTime(g.at)}</span>
        <span className="prow-main">
          <span className="prow-title">{risky && <span role="img" aria-label={t('Œuvre protégée')} title={t('Œuvre protégée : risque de réclamation de droits d’auteur')}>⚠️ </span>}{title}</span>
          <span className="prow-plats" aria-hidden="true">
            {g.items.map((i, n) => (trialCount > 1 && isTrialItem(i) && i !== g.items.find(isTrialItem)) ? null
              : <span key={`${i.kind}-${i.id}`} className={`ppill ${states[n]}`}><PlatformLogo platform={i.platform} size={14} /></span>)}
            {trialCount > 1 && <span className="chip chip-sm trial-chip">{t('essai ×{n}', { n: trialCount })}</span>}
            {mark && (
              <span className={`chip chip-sm prow-kind${mark.n != null ? ' has-n' : ''}`} title={markText}>
                <Icon name={KIND_ICON[mark.kind]} size={12} /><span className="prow-kind-text">{markText}</span>
                {mark.n != null && <span className="prow-kind-n">{mark.n}</span>}
              </span>
            )}
            {removed && <span className="chip chip-sm status-warn">{t('Média supprimé')}</span>}
            {/* Vues : sur la ligne des plateformes, à droite (plus dans le coin de la carte, où « 20,4 k » débordait). */}
            {!failed && !planned && views > 0 && (
              <span className="prow-views" title={t(viewsTitleOf(g.items), { n: short(views) })}>
                <Icon name="eye" size={13} /><span>{short(views)}</span>
              </span>
            )}
          </span>
        </span>
        <span className={`prow-side${failed ? ' err' : ''}`}>
          {failed ? (failed > 1 ? t('{n} échecs', { n: failed }) : t('{n} échec', { n: failed })) : ''}
        </span>
      </button>
      {withMenu && (
        <button ref={more} id={moreId} type="button" className="prow-more" aria-haspopup="menu" aria-expanded={expanded}
                aria-controls={expanded ? menu.menuId : undefined}
                aria-label={t('Actions sur « {title} »', { title })} title={t('Plus d’actions')}
                onClick={() => openFromButton('first')}
                onKeyDown={e => { const k = opensMenu(e.key); if (k) { e.preventDefault(); if (!expanded) openFromButton(k) } }}>
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>
        </button>
      )}
    </div>
  )
}

export const HASHTAG = /#[^\s#.,;!?]+/g

/** Confirmation de « Publier maintenant » pour une seule cible : phrase par nature (logique commune). */
function publishNowAsk(item: Extract<CalendarItem, { kind: 'target' }>, kind: string | null | undefined): ConfirmOptions {
  const s: PlanningSubject = { postId: item.post_id, kind, targets: [item], published: [], complete: false }
  const a = planningActions(s, { canEdit: true }).find(x => x.id === 'publishNow')
  const c = a && confirmationOf(a, s, t)
  return c || { message: t('Publier maintenant sur {platform} ?', { platform: PLATFORM_LABEL[item.platform] }), confirmLabel: t('Publier maintenant') }
}

export function PlatformCard({ item, common, open, onToggle, onChanged, targets = [], post, trial, kind }: {
  item: CalendarItem; common: string; open: boolean; onToggle: () => void; onChanged: () => void; targets?: Target[]
  /** Publication relue : son fichier retiré du stockage grise « Publier maintenant » et « Relancer ». */
  post?: Post | null
  trial?: { n: number; total: number }
  /** Nature de la publication (Post.kind ; absent : inconnue). */
  kind?: string | null
}) {
  const { config } = useSession()
  const st = stateOf(item)
  const inbox = item.kind === 'target' && item.status === 'INBOX'
  // À publier à la main (publication programmée coupée pour la plateforme) : la fiche s'ouvre sur « Publier moi-même ».
  const byHand = item.kind === 'target' && item.status === 'MANUAL'
  const paused = item.kind === 'target' ? pausedRights(item, item.post_kind) : null
  const buttons = item.kind === 'target' ? targetButtons(item) : { retry: false, byHand: false }
  const blocked = item.kind === 'target' ? cardBlocked(item, post) : null
  // Cible publiée derrière la carte (vidéo relevée : retrouvée dans la publication) : son lien se corrige.
  const published = item.kind === 'target' ? (item.status === 'PUBLISHED' ? item : null)
    : targets.find(x => x.status === 'PUBLISHED' && x.platform === item.platform && x.account_id === item.account_id && x.external_id === item.external_id) || null
  const [editing, setEditing] = useState(false)
  const [manual, setManual] = useState(false)
  const [linkEdit, setLinkEdit] = useState(false)
  const [applied, setApplied] = useState<string[]>([])
  const startEdit = (on: boolean) => { if (on) setApplied([]); setEditing(on) }
  const saved = (lines: string[]) => { setApplied(lines); setEditing(false); onChanged() }
  useEditOpen(open && (editing || linkEdit))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const act = async (fn: () => Promise<unknown>, ask?: ConfirmOptions) => {
    if (ask && !await confirmDialog(ask)) return
    setErr(''); setBusy(true)
    try { await fn(); onChanged() } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const o = item.kind === 'target' ? item.options || {} : {}
  // Seulement ce qui diffère du commun.
  const diffs: [string, string][] = []
  if (item.kind === 'target') {
    // Texte propre (clé du registre commun), puis les réglages propres à la plateforme (registre du site).
    const cm = cmPlatform(item.platform)
    const own = o[isPlatform(item.platform) ? platformDef(item.platform).textKey : 'description']
    if (own && item.status !== 'INBOX' && String(own).trim() !== common.trim()) diffs.push([cm ? cm.sheet.ownLabel() : t('Légende'), String(own)])
    if (cm) diffs.push(...cm.sheet.diffs(o, item.status))
  }
  const url = item.kind === 'video' ? item.url : item.url
  const when = item.kind === 'target' ? (item.published_at || item.scheduled_at) : item.at
  return (
    <div className={`pcard ${st}`}>
      <button type="button" className="pcard-head" aria-expanded={open} onClick={onToggle}>
        {trial && item.kind === 'target'
          ? <span className="trial-thumb" aria-hidden="true">
              <img src={`/api/cm/posts/${item.post_id}/thumbnail`} alt="" loading="lazy" onError={e => { e.currentTarget.style.visibility = 'hidden' }} />
              <PlatformLogo platform={item.platform} size={14} />
            </span>
          : <PlatformLogo platform={item.platform} size={22} />}
        <span className="grow col" style={{ minWidth: 0, gap: 0, textAlign: 'left' }}>
          <span className="strong">{PLATFORM_LABEL[item.platform]}{trial && <span className="chip chip-sm trial-chip">{t('Reel d’essai · version {n}/{total}', trial)}</span>}</span>
          <span className="small muted ellipsis">{item.account_name} · {inbox ? t('brouillon envoyé {date}', { date: fmtDateTime(when) }) : byHand ? t('à publier depuis le {date}', { date: fmtDateTime(when) }) : st === 'planned' ? t('prévue {date}', { date: fmtDateTime(when) }) : t('publiée {date}', { date: fmtDateTime(when) })}</span>
        </span>
        <span className={`small strong pstate ${st}`}>
          {inbox ? t('À publier dans l’app') : byHand ? t('À publier à la main') : paused ? t(PAUSED_LABEL) : t(STATE_LABEL[st])}
        </span>
        <Icon name="down" size={16} />
      </button>
      {item.kind === 'target' && item.status === 'FAILED' && item.error_message && <p className="pcard-err">{item.error_message}</p>}
      {paused && <p className="pcard-err">{t(paused.text, { network: paused.network, nature: paused.nature ? t(paused.nature) : '' })}</p>}
      {open && (
        <div className="pcard-body">
          {item.kind === 'target' && item.notice && <Msg>{item.notice}</Msg>}
          {url && <a className="linkbtn" href={url} target="_blank" rel="noreferrer">{t('Voir sur {platform}', { platform: PLATFORM_LABEL[item.platform] })} <Icon name="external" size={14} /></a>}
          {diffs.length > 0 ? (
            <dl className="rx-dl pdl">{diffs.flatMap(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`} className="clamp3" style={{ whiteSpace: 'pre-wrap' }}>{v}</dd>])}</dl>
          ) : item.kind === 'target' ? <p className="small muted" style={{ margin: 0 }}>{t('Rien de propre à {platform} : texte commun.', { platform: PLATFORM_LABEL[item.platform] })}</p> : null}
          {item.kind === 'target' && item.platform === 'tiktok' && o.mode !== 'draft' && !!o.cover_image && <TikTokCoverDownload postId={item.post_id} />}
          {item.kind === 'video' && (
            // Chiffres que l'API déclare pour la plateforme (/config → stats_metrics, sinon le registre commun) :
            // Facebook n'a ni partages ni enregistrements, rien n'est affiché pour eux ; commentaires, partages et
            // enregistrements pas encore relevés restent masqués (vues et j'aime : « — »).
            <div className="row small" style={{ gap: 14 }}>
              {shownMetrics(item.platform, item, config?.stats_metrics?.[item.platform]).map(m => (
                <span key={m.metric}><b>{num(m.value)}</b> {t(m.label)}</span>
              ))}
            </div>
          )}
          {err && <Msg kind="err">{err}</Msg>}
          {applied.length > 0 && <Msg kind="ok">{applied.map(l => <span key={l} style={{ display: 'block' }}>{l}</span>)}</Msg>}
          {item.kind === 'target' && item.platform === 'youtube' && <YouTubeTargetEdit item={item} post={post} common={common} editing={editing} onEditing={startEdit} onChanged={onChanged} onSaved={saved} />}
          {item.kind === 'target' && editing && item.platform !== 'youtube' && (item.platform === 'threads' && item.post_kind && isThreadsTextKind(item.post_kind)
            ? <ThreadsKindEdit item={item} kind={item.post_kind} targets={targets} onDone={saved} onCancel={() => setEditing(false)} />
            : <EditInline item={item} targets={targets} onDone={saved} onCancel={() => setEditing(false)} />)}
          {item.kind === 'target' && !editing && buttons.byHand && (inbox || byHand || item.status === 'FAILED' || (item.status === 'SCHEDULED' && manual)) && (
            <ManualBox item={item} common={common} busy={busy} act={act} kind={kind} onClose={item.status === 'SCHEDULED' ? () => setManual(false) : undefined} />
          )}
          {published && (linkEdit
            ? <LinkEdit target={published} busy={busy} act={act} kind={kind} onDone={() => setLinkEdit(false)} />
            : <button type="button" className="linkbtn" style={{ alignSelf: 'flex-start', minHeight: 32 }} disabled={busy} onClick={() => setLinkEdit(true)}>
                {published.url ? t('Modifier le lien') : t('Ajouter le lien')}
              </button>)}
          {blocked && item.kind === 'target' && !editing && (item.status === 'SCHEDULED' || item.status === 'FAILED') && <p className="small muted" style={{ margin: 0 }}>{t(blocked)}</p>}
          {item.kind === 'target' && !editing && !inbox && (
            <div className="row" style={{ gap: 8 }}>
              {buttons.byHand && item.status === 'SCHEDULED' && !manual && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setManual(true)}>{t('Publier moi-même')}</button>}
              {item.status === 'SCHEDULED' && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => startEdit(true)}>{t('Changer l’heure ou le texte')}</button>}
              {item.status === 'SCHEDULED' && <button type="button" className="btn btn-sm" disabled={busy || !!blocked} onClick={() => act(() => publishNow(item.id), publishNowAsk(item, kind))}>{t('Publier maintenant')}</button>}
              {(buttons.retry || (blocked && item.status === 'FAILED')) && <button type="button" className="btn btn-sm btn-primary" disabled={busy || !!blocked} onClick={() => act(() => retryTarget(item.id))}>{t('Relancer')}</button>}
              {item.can_edit && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => act(() => cancelTarget(item.id), { message: t('Annuler la publication sur {platform} ?', { platform: PLATFORM_LABEL[item.platform] }), confirmLabel: t('Annuler la publication'), cancelLabel: t('Garder'), danger: true })}>{t('Annuler')}</button>}
              {!item.can_edit && item.can_cancel && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => act(() => cancelTarget(item.id), { message: byHand ? t('Retirer cette publication à faire à la main sur {platform} du planning ?', { platform: PLATFORM_LABEL[item.platform] }) : t('Retirer cette publication en échec sur {platform} du planning ? Vous pourrez rajouter la plateforme ensuite.', { platform: PLATFORM_LABEL[item.platform] }), confirmLabel: t('Retirer'), danger: true })}>{t('Retirer')}</button>}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

/** Préparation de la vidéo fusionnée : redemandée toutes les 3 s, 15 minutes au plus. */
const TIKTOK_POLL_MS = 3000
const TIKTOK_POLL_MAX = 300

/** Vidéo telle qu'elle partira sur TikTok, l'image importée en dernière image (préparée par le serveur à la demande). */
function TikTokCoverDownload({ postId }: { postId: number }) {
  const [state, setState] = useState<'idle' | 'busy' | 'failed'>('idle')
  const start = async () => {
    setState('busy')
    try {
      for (let i = 0; i < TIKTOK_POLL_MAX; i++) {
        const r = await tiktokVideo(postId)
        if (r.ready && r.url) {
          const a = document.createElement('a')
          a.href = r.url
          a.download = `cm-${postId}-tiktok.mp4`
          document.body.append(a)
          a.click()
          a.remove()
          setState('idle')
          return
        }
        await new Promise(resolve => { window.setTimeout(resolve, TIKTOK_POLL_MS) })
      }
      setState('failed')
    } catch {
      setState('failed')
    }
  }
  return (
    <div className="col" style={{ gap: 4 }}>
      <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} disabled={state === 'busy'} onClick={start}>
        <Icon name="download" size={14} />{state === 'busy' ? t('Préparation de la vidéo…') : t('Télécharger avec la couverture')}
      </button>
      <span className="field-hint">{state === 'failed' ? t('Téléchargement impossible : réessayez.') : t('La vidéo telle qu’elle partira sur TikTok, l’image ajoutée à la fin. Sa préparation peut prendre une minute.')}</span>
    </div>
  )
}

/** Publier soi-même : textes à copier, « Publié dans l'app » (lien facultatif). Brouillon TikTok (arrivé sans
 *  légende) : aussi « Renvoyer le brouillon » et « Retirer ». Publication ratée : ouvert d'office ; prévue : derrière
 *  « Publier moi-même » (la publication prévue est alors retirée, rien ne part en double). */
function ManualBox({ item, common, busy, act, onClose, kind }: {
  item: Extract<CalendarItem, { kind: 'target' }>; common: string; busy: boolean; onClose?: () => void
  act: (fn: () => Promise<unknown>, ask?: ConfirmOptions) => Promise<void>
  kind?: string | null
}) {
  const notVideo = !!kind && kind !== 'video'   // image, texte, carrousel (Threads, Facebook) : textes neutres
  const inbox = item.status === 'INBOX'
  const name = PLATFORM_LABEL[item.platform]
  const texts = manualTexts(item, common)
  const [copied, setCopied] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  useEditOpen(asking)
  const [link, setLink] = useState('')
  const ok = linkOk(item.platform, link)
  const copy = async (k: string, v: string) => {
    try { await navigator.clipboard.writeText(v); setCopied(k); setTimeout(() => setCopied(null), 2000) } catch { /* presse-papiers refusé */ }
  }
  const done = (url?: string) => (inbox ? markPublished(item.id, url) : publishedByHand(item.id, url))
  return (
    <div className="col" style={{ gap: 10 }}>
      {inbox
        ? <p className="small" style={{ margin: 0 }}>{t('La vidéo est dans vos brouillons TikTok,')} <b>{t('sans légende')}</b>{t(' : ouvrez l’app, collez la légende, publiez, puis revenez ici.')}</p>
        : item.status === 'MANUAL' && !notVideo
        ? <p className="small" style={{ margin: 0 }}>{t('C’est l’heure : téléchargez la vidéo et la miniature (bouton Télécharger sous l’aperçu), copiez le texte, publiez dans {name}, puis revenez ici.', { name })}</p>
        : <p className="small" style={{ margin: 0 }}>{notVideo ? t('Copiez le texte, publiez vous-même dans {name}, puis revenez ici.', { name }) : t('Copiez le texte, publiez la vidéo vous-même dans {name}, puis revenez ici.', { name })}</p>}
      {texts.map(([k, v]) => (
        <div key={k} className="col" style={{ gap: 6 }}>
          <span className="tiny muted">{t(k)}</span>
          <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', background: 'var(--bg)', borderRadius: 10, padding: '10px 12px' }}>{v}</p>
          <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => copy(k, v)} aria-live="polite" aria-label={t('Copier : {what}', { what: t(k) })}>
            <Icon name="check" size={14} />{copied === k ? t('Copié') : t('Copier')}
          </button>
        </div>
      ))}
      {asking ? (
        <form className="col" style={{ gap: 8 }} onSubmit={e => { e.preventDefault(); if (ok) act(() => done(link.trim() || undefined)) }}>
          <label className="col" style={{ gap: 4 }}>
            <span className="small">{notVideo ? t('Lien de la publication {name}', { name }) : t('Lien de la vidéo {name}', { name })} <span className="muted">{t('(facultatif)')}</span></span>
            <input className="input" type="url" inputMode="url" placeholder={LINK_EXAMPLE[item.platform] ?? 'https://…'} value={link} onChange={e => setLink(e.target.value)}
              aria-invalid={!ok} />
          </label>
          {!ok && <span className="small" style={{ color: 'var(--danger)' }}>{t('Collez un lien {name} (ou laissez vide).', { name })}</span>}
          <div className="row" style={{ gap: 8 }}>
            <button type="submit" className="btn btn-sm btn-primary" disabled={busy || !ok}>{t('Marquer publiée')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAsking(false)}>{t('Annuler')}</button>
          </div>
        </form>
      ) : (
        <>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => setAsking(true)}>{t('Publié dans l’app')}</button>
            {inbox && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => act(() => resendDraft(item.id), { message: t('Renvoyer la vidéo dans vos brouillons TikTok ? (à faire seulement si le brouillon a été supprimé)'), confirmLabel: t('Renvoyer') })}>{t('Renvoyer le brouillon')}</button>}
            {inbox && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy}
                    onClick={() => act(() => cancelTarget(item.id), { message: t('Retirer ce brouillon du planning ? Il reste dans vos brouillons TikTok : supprimez-le vous-même dans l’app.'), confirmLabel: t('Retirer'), danger: true })}>{t('Retirer')}</button>}
            {onClose && <button type="button" className="btn btn-sm btn-ghost" onClick={onClose}>{t('Fermer')}</button>}
          </div>
          {item.status === 'SCHEDULED' && <p className="tiny muted" style={{ margin: 0 }}>{t('« Publié dans l’app » : collez le lien si vous l’avez. La publication prévue est alors retirée, rien ne partira en double.')}</p>}
        </>
      )}
    </div>
  )
}

/** Lien d'une publication publiée, corrigé ou retiré (vide). */
function LinkEdit({ target, busy, act, onDone, kind }: {
  target: Target; busy: boolean; onDone: () => void
  act: (fn: () => Promise<unknown>, ask?: ConfirmOptions) => Promise<void>
  kind?: string | null
}) {
  const notVideo = !!kind && kind !== 'video'
  const name = PLATFORM_LABEL[target.platform]
  const [link, setLink] = useState(target.url || '')
  const ok = linkOk(target.platform, link)
  return (
    <form className="col" style={{ gap: 8 }} onSubmit={e => { e.preventDefault(); if (ok) act(async () => { await fixLink(target.id, link.trim()); onDone() }) }}>
      <label className="col" style={{ gap: 4 }}>
        <span className="small">{notVideo ? t('Lien de la publication {name}', { name }) : t('Lien de la vidéo {name}', { name })} <span className="muted">{t('(vide pour le retirer)')}</span></span>
        <input className="input" type="url" inputMode="url" placeholder={LINK_EXAMPLE[target.platform] ?? 'https://…'} value={link} onChange={e => setLink(e.target.value)} aria-invalid={!ok} autoFocus />
      </label>
      {!ok && <span className="small" style={{ color: 'var(--danger)' }}>{t('Collez un lien {name} (ou laissez vide).', { name })}</span>}
      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="btn btn-sm btn-primary" disabled={busy || !ok}>{t('Enregistrer le lien')}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onDone}>{t('Annuler')}</button>
      </div>
    </form>
  )
}

/** Titre de la publication, modifiable à tout statut ; une plateforme pas encore partie qui reprenait l'ancien titre
 *  prend le nouveau (serveur). */
export function PostTitle({ post, title, canEdit, onSaved }: { post: Post | null; title: string; canEdit: boolean; onSaved: (p: Post) => void }) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState('')
  useEditOpen(editing)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (!editing || !post) return (
    <div className="row-nw" style={{ gap: 8, alignItems: 'baseline', minWidth: 0 }}>
      <h2 className="pub-title">{title}</h2>
      {post && canEdit && <button type="button" className="linkbtn" style={{ flex: 'none' }} onClick={() => { setValue(post.title || ''); setErr(''); setEditing(true) }}
                                  aria-label={t('Modifier le titre')}>{t('Modifier')}</button>}
    </div>
  )
  const save = async () => {
    const next = value.trim()
    if (!next) return setErr(t('Le titre ne peut pas être vide.'))
    if (next === post.title) { setEditing(false); return }
    setBusy(true); setErr('')
    try { onSaved(await patchPost(post.id, { title: next })); setEditing(false) }
    catch (e) { setErr((e as ApiError)?.data?.message || (e as Error).message) } finally { setBusy(false) }
  }
  return (
    <form className="col" style={{ gap: 8 }} onSubmit={e => { e.preventDefault(); void save() }}>
      <input className="input" value={value} maxLength={200} disabled={busy} autoFocus onChange={e => setValue(e.target.value)} aria-label={t('Titre de la publication')} />
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setEditing(false)}>{t('Annuler')}</button>
      </div>
    </form>
  )
}

/** Droits d'auteur de l'œuvre : bandeau d'avertissement (protégée ou inconnue) et réglage. */
export function RightsBox({ post, onSaved }: { post: Post; onSaved: (p: Post) => void }) {
  const [editing, setEditing] = useState(false)
  const [rights, setRights] = useState<Rights>(post.rights || 'unknown')
  const [note, setNote] = useState(post.rights_note || '')
  useEditOpen(editing)
  const [err, setErr] = useState('')
  const risky = post.rights === 'protected' || post.rights === 'unknown'
  const save = async () => {
    setErr('')
    try { onSaved({ ...(await patchPost(post.id, { rights, rights_note: note })) }); setEditing(false) } catch (e) { setErr((e as Error).message) }
  }
  return (
    <section className="col" style={{ gap: 8 }} aria-label={t('Droits d’auteur')}>
      {risky && <div role="alert" className="msg msg-warn" style={{ margin: 0 }}>{t(RIGHTS_WARNING)}</div>}
      {!editing ? (
        <div className="row small" style={{ gap: 8, alignItems: 'center' }}>
          <span className="muted">{t('Droits :')}</span>
          <b>{post.rights ? t(RIGHTS_LABEL[post.rights]) : t('Non précisés')}</b>
          {post.rights_note && <span className="muted ellipsis" style={{ minWidth: 0 }}>· {post.rights_note}</span>}
          <button type="button" className="linkbtn" onClick={() => setEditing(true)}>{t('Modifier')}</button>
        </div>
      ) : (
        <div className="col" style={{ gap: 8 }}>
          <div className="seg" role="radiogroup" aria-label={t('Droits d’auteur')}>
            {(['public_domain', 'protected', 'unknown'] as Rights[]).map(r => (
              <button key={r} type="button" role="radio" aria-checked={rights === r} aria-pressed={rights === r} onClick={() => setRights(r)}>{t(RIGHTS_LABEL[r])}</button>
            ))}
          </div>
          <input className="input" value={note} maxLength={300} onChange={e => setNote(e.target.value)} placeholder={t('Note (ex. reprise — Wicked, Stephen Schwartz)')} aria-label={t('Note sur les droits')} />
          {err && <Msg kind="err">{err}</Msg>}
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm btn-primary" onClick={save}>{t('Enregistrer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(false)}>{t('Annuler')}</button>
          </div>
        </div>
      )}
    </section>
  )
}

/** Références de la publication ({url_music}… des mots-clés : Commentaires → Mot-clé → Références) : une valeur par
 *  clé du tiroir ; vide = pas de valeur (rien n'est envoyé par un mot-clé qui la cite). Rien sans fonction ni clé.
 *  Version d'essai (`variant_of`) : sans valeur à elle, elle prend celle de sa publication principale (comme le serveur
 *  pour les commentaires) ; affichée « héritée ». */
export function ReferencesBox({ post, onSaved }: { post: Post; onSaved: (p: Post) => void }) {
  const on = useSession().config?.features?.references === true
  const [keys, setKeys] = useState<RefKey[] | null>(null)
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState<Record<string, string>>({})
  useEditOpen(editing)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const org = post.org_id ?? null
  useEffect(() => { if (on) getReferences(org).then(setKeys).catch(() => setKeys([])) }, [on, org])
  const [parentRefs, setParentRefs] = useState<Record<string, string>>({})
  const parentChanged = useChanged(on, post.variant_of)
  if (parentChanged) setParentRefs({})
  useEffect(() => {
    if (on && post.variant_of) getPost(post.variant_of).then(p => setParentRefs(p.references || {})).catch(() => {})
  }, [on, post.variant_of])
  if (!on || !keys?.length) return null
  const current = post.references || {}
  // Valeur lue par un mot-clé : la sienne, sinon celle de la publication principale.
  const shown = (k: string) => current[k] || parentRefs[k] || ''
  const start = () => { setValues(Object.fromEntries(keys.map(k => [k.key, current[k.key] || '']))); setErr(''); setEditing(true) }
  const bad = keys.map(k => [k, refValueError(k.kind, values[k.key] || '')] as const).find(([, e]) => e)
  const save = async () => {
    if (bad) return setErr(bad[1] === 'not_url' ? t('« {label} » : lien attendu (https://…).', { label: bad[0].label }) : t('« {label} » : valeur trop longue.', { label: bad[0].label }))
    const changes = refChanges(current, values)
    if (!Object.keys(changes).length) { setEditing(false); return }
    setBusy(true); setErr('')
    try { onSaved(await patchPost(post.id, { references: changes })); setEditing(false) }
    catch (e) { setErr((e as ApiError)?.data?.message || (e as Error).message) } finally { setBusy(false) }
  }
  return (
    <section className="col" style={{ gap: 8 }} aria-label={t('Références')}>
      {!editing ? (
        <div className="col small" style={{ gap: 2 }}>
          <div className="row" style={{ gap: 8, alignItems: 'center' }}>
            <span className="muted">{t('Références :')}</span>
            {keys.every(k => !shown(k.key)) && <b>{t('aucune valeur')}</b>}
            <button type="button" className="linkbtn" onClick={start}>{t('Modifier')}</button>
          </div>
          {keys.filter(k => shown(k.key)).map(k => (
            <div key={k.key} className="row-nw" style={{ gap: 6, minWidth: 0 }}>
              <span className="muted" style={{ flex: 'none' }}>{k.label}</span>
              {k.kind === 'url'
                ? <a className="ellipsis" style={{ minWidth: 0 }} href={shown(k.key)} target="_blank" rel="noreferrer">{shown(k.key)}</a>
                : <span className="ellipsis" style={{ minWidth: 0 }}>{shown(k.key)}</span>}
              {!current[k.key] && <span className="tiny muted" style={{ flex: 'none' }}>{t('héritée de la version principale')}</span>}
            </div>
          ))}
        </div>
      ) : (
        <div className="col" style={{ gap: 8 }}>
          {keys.map(k => (
            <label key={k.key} className="field">
              <span>{k.label} <code className="tiny muted">{`{${k.key}}`}</code></span>
              <input className="input" value={values[k.key] || ''} maxLength={1000} onChange={e => setValues(v => ({ ...v, [k.key]: e.target.value }))}
                     type={k.kind === 'url' ? 'url' : 'text'} inputMode={k.kind === 'url' ? 'url' : undefined}
                     placeholder={parentRefs[k.key] || (k.kind === 'url' ? 'https://…' : '')}
                     aria-invalid={!!refValueError(k.kind, values[k.key] || '')} />
            </label>
          ))}
          <span className="tiny muted">{post.variant_of
            ? t('Vide : la valeur de la version principale (si elle en a une) ; sinon un mot-clé qui la cite n’envoie rien pour cette publication.')
            : t('Vide : pas de valeur, un mot-clé qui la cite n’envoie rien pour cette publication.')}</span>
          {err && <Msg kind="err">{err}</Msg>}
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={save}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(false)}>{t('Annuler')}</button>
          </div>
        </div>
      )}
    </section>
  )
}

function EditInline({ item, targets, onDone, onCancel }: {
  item: Extract<CalendarItem, { kind: 'target' }>; targets: readonly Target[]; onDone: (applied: string[]) => void; onCancel: () => void
}) {
  // Heure envoyée seulement si elle change : le champ n'a pas les secondes, qui compteraient sinon comme un changement
  // (reporté aux autres plateformes avec « Appliquer aussi »).
  const [start] = useState(() => toLocalInput(new Date(item.scheduled_at)))
  const [when, setWhen] = useState(start)
  // Texte modifiable (clé `editKey` du registre commun) ; libellé, champ et texte figé : registre du site.
  const key = isPlatform(item.platform) ? platformDef(item.platform).editKey : 'title'
  const edit = cmPlatform(item.platform)?.sheet.edit
  const [text, setText] = useState(String(item.options[key] ?? ''))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const editText = !edit?.locked?.(item.options)
  const apply = useApplyOthers(item.id, targets)
  const save = async () => {
    setBusy(true); setErr('')
    try { onDone(await apply.save({ ...(when !== start ? { scheduled_at: new Date(when).toISOString() } : {}), ...(editText ? { options: { [key]: text } } : {}) })) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 10 }}>
      <DateParts label={t('Date et heure')} value={new Date(when)} onChange={d => setWhen(toLocalInput(d))} disabled={busy} />
      {editText && (
        <label className="field">{edit ? edit.label() : t('Légende')}
          {edit?.input ? <input className="input" value={text} maxLength={edit.input.maxLength} onChange={e => setText(e.target.value)} />
            : <textarea className="textarea" value={text} onChange={e => setText(e.target.value)} />}
        </label>
      )}
      <ApplyOthers state={apply} busy={busy} />
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm" onClick={onCancel}>{t('Annuler')}</button>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={save}>{t('Enregistrer')}</button>
      </div>
    </div>
  )
}
