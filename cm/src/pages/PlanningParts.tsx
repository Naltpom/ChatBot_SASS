// Planning : une ligne par vidéo et UNE fenêtre de publication (maquette Claude Design, itération 3).
// Ligne : heure, titre court, logos des plateformes (plein = publiée, pointillé = programmée, rouge = échec),
// bordure gauche à la couleur du groupe. Fenêtre : média 9:16 (lit la vidéo), titre en gros, commun à
// toutes les plateformes (légende petite et repliable, hashtags), puis une carte par plateforme qui se déplie
// sur place : seulement ce qui diffère, ses chiffres, le lien de la publication et ses actions.
import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import {
  ApiError, cancelTarget, fixLink, getAsset, getPost, getReferences, markPublished, patchPost, patchTarget, publishNow, publishedByHand, resendDraft, retryTarget, PLATFORM_LABEL,
  RIGHTS_LABEL, RIGHTS_WARNING, type Rights,
  type Asset, type CalendarItem, type Group, type Post, type RefKey, type Target,
} from '../api'
import { refChanges, refValueError } from '../core/references.ts'
import { isThreadsTextKind } from '../core/threads-kinds'
import { linkOk, LINK_EXAMPLE, manualTexts } from '../manual'
import { PlatformLogo } from '../components/PlatformLogo'
import { Icon, Msg, Sheet, type IconName } from '../components/ui'
import { fromKeyboard, opensMenu } from '../components/action-menu-logic.ts'
import { confirmDialog, type ConfirmOptions } from '../components/confirm'
import { fmtDateTime, fmtDuration, fmtTime, num, short, toLocalInput } from '../format'
import { useSession } from '../session'
import { useChanged } from '../hooks'
import { t } from '../i18n'
import { can, cmPlatform, isPlatform, platformDef } from '../platforms'
import { GroupAvatar } from '../components/GroupAvatar'
import {
  confirmationOf, fetchedKind, mediaPreview, planningActions, shownMetrics, type PlanningSubject,
} from '../core/planning-actions.ts'
import { cardKey, hasMenu, kindMarkOf, targetButtons, viewsTitleOf } from './planning-menu.ts'
import type { PlanMenu } from './PlanningMenu'
import { TrialCompare } from './TrialCompare'
import { ThreadsKindEdit } from './ThreadsKindEdit'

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
const isTrialItem = (i: CalendarItem) => i.kind === 'target' && can(i.platform, 'trials') && (i.variant_of != null || !!(i.options as { trial?: unknown } | undefined)?.trial)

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
              aria-label={`${fmtTime(g.at)}, ${title}${group ? `, ${t('groupe {name}', { name: group.name })}` : ''}${markText ? `, ${markText}` : ''} : ${g.items.map((i, n) => `${PLATFORM_LABEL[i.platform]} ${t(STATE_LABEL[states[n]]).toLowerCase()}`).join(', ')}`}>
        <span className="prow-time">{fmtTime(g.at)}</span>
        <span className="prow-main">
          <span className="prow-title">{risky && <span role="img" aria-label={t('Œuvre protégée')} title={t('Œuvre protégée : risque de réclamation de droits d’auteur')}>⚠️ </span>}{title}</span>
          <span className="prow-plats" aria-hidden="true">
            {g.items.map((i, n) => (trialCount > 1 && isTrialItem(i) && i !== g.items.find(isTrialItem)) ? null
              : <span key={`${i.kind}-${i.id}`} className={`ppill ${states[n]}`}><PlatformLogo platform={i.platform} size={14} /></span>)}
            {trialCount > 1 && <span className="chip chip-sm trial-chip">{t('essai ×{n}', { n: trialCount })}</span>}
            {mark && <span className="chip chip-sm prow-kind"><Icon name={KIND_ICON[mark.kind]} size={12} />{markText}</span>}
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

const HASHTAG = /#[^\s#.,;!?]+/g

/** Confirmation de « Publier maintenant » pour une seule cible : phrase par nature (logique commune). */
function publishNowAsk(item: Extract<CalendarItem, { kind: 'target' }>, kind: string | null | undefined): ConfirmOptions {
  const s: PlanningSubject = { postId: item.post_id, kind, targets: [item], published: [], complete: false }
  const a = planningActions(s, { canEdit: true }).find(x => x.id === 'publishNow')
  const c = a && confirmationOf(a, s, t)
  return c || { message: t('Publier maintenant sur {platform} ?', { platform: PLATFORM_LABEL[item.platform] }), confirmLabel: t('Publier maintenant') }
}

function PlatformCard({ item, common, open, onToggle, onChanged, targets = [], trial, kind }: {
  item: CalendarItem; common: string; open: boolean; onToggle: () => void; onChanged: () => void; targets?: Target[]
  trial?: { n: number; total: number }
  /** Nature de la publication (Post.kind ; absent : inconnue). */
  kind?: string | null
}) {
  const { config } = useSession()
  const st = stateOf(item)
  const inbox = item.kind === 'target' && item.status === 'INBOX'
  // À publier à la main (publication programmée coupée pour la plateforme) : la fiche s'ouvre sur « Publier moi-même ».
  const byHand = item.kind === 'target' && item.status === 'MANUAL'
  const buttons = item.kind === 'target' ? targetButtons(item) : { retry: false, byHand: false }
  // Cible publiée derrière la carte (vidéo relevée : retrouvée dans la publication) : son lien se corrige.
  const published = item.kind === 'target' ? (item.status === 'PUBLISHED' ? item : null)
    : targets.find(x => x.status === 'PUBLISHED' && x.platform === item.platform && x.account_id === item.account_id && x.external_id === item.external_id) || null
  const [editing, setEditing] = useState(false)
  const [manual, setManual] = useState(false)
  const [linkEdit, setLinkEdit] = useState(false)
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
        <span className={`small strong pstate ${st}`}>{inbox ? t('À publier dans l’app') : byHand ? t('À publier à la main') : t(STATE_LABEL[st])}</span>
        <Icon name="down" size={16} />
      </button>
      {item.kind === 'target' && item.status === 'FAILED' && item.error_message && <p className="pcard-err">{item.error_message}</p>}
      {open && (
        <div className="pcard-body">
          {item.kind === 'target' && item.notice && <Msg>{item.notice}</Msg>}
          {url && <a className="linkbtn" href={url} target="_blank" rel="noreferrer">{t('Voir sur {platform}', { platform: PLATFORM_LABEL[item.platform] })} <Icon name="external" size={14} /></a>}
          {diffs.length > 0 ? (
            <dl className="rx-dl pdl">{diffs.flatMap(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`} className="clamp3" style={{ whiteSpace: 'pre-wrap' }}>{v}</dd>])}</dl>
          ) : item.kind === 'target' ? <p className="small muted" style={{ margin: 0 }}>{t('Rien de propre à {platform} : texte commun.', { platform: PLATFORM_LABEL[item.platform] })}</p> : null}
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
          {item.kind === 'target' && editing && (item.platform === 'threads' && item.post_kind && isThreadsTextKind(item.post_kind)
            ? <ThreadsKindEdit item={item} kind={item.post_kind} onDone={() => { setEditing(false); onChanged() }} onCancel={() => setEditing(false)} />
            : <EditInline item={item} onDone={() => { setEditing(false); onChanged() }} onCancel={() => setEditing(false)} />)}
          {item.kind === 'target' && !editing && buttons.byHand && (inbox || byHand || item.status === 'FAILED' || (item.status === 'SCHEDULED' && manual)) && (
            <ManualBox item={item} common={common} busy={busy} act={act} kind={kind} onClose={item.status === 'SCHEDULED' ? () => setManual(false) : undefined} />
          )}
          {published && (linkEdit
            ? <LinkEdit target={published} busy={busy} act={act} kind={kind} onDone={() => setLinkEdit(false)} />
            : <button type="button" className="linkbtn" style={{ alignSelf: 'flex-start', minHeight: 32 }} disabled={busy} onClick={() => setLinkEdit(true)}>
                {published.url ? t('Modifier le lien') : t('Ajouter le lien')}
              </button>)}
          {item.kind === 'target' && !editing && !inbox && (
            <div className="row" style={{ gap: 8 }}>
              {buttons.byHand && item.status === 'SCHEDULED' && !manual && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setManual(true)}>{t('Publier moi-même')}</button>}
              {item.status === 'SCHEDULED' && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setEditing(true)}>{t('Changer l’heure ou le texte')}</button>}
              {item.status === 'SCHEDULED' && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => act(() => publishNow(item.id), publishNowAsk(item, kind))}>{t('Publier maintenant')}</button>}
              {buttons.retry && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => act(() => retryTarget(item.id))}>{t('Relancer')}</button>}
              {item.can_edit && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => act(() => cancelTarget(item.id), { message: t('Annuler la publication sur {platform} ?', { platform: PLATFORM_LABEL[item.platform] }), confirmLabel: t('Annuler la publication'), cancelLabel: t('Garder'), danger: true })}>{t('Annuler')}</button>}
              {!item.can_edit && item.can_cancel && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => act(() => cancelTarget(item.id), { message: byHand ? t('Retirer cette publication à faire à la main sur {platform} du planning ?', { platform: PLATFORM_LABEL[item.platform] }) : t('Retirer cette publication en échec sur {platform} du planning ? Vous pourrez rajouter la plateforme ensuite.', { platform: PLATFORM_LABEL[item.platform] }), confirmLabel: t('Retirer'), danger: true })}>{t('Retirer')}</button>}
            </div>
          )}
        </div>
      )}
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
        ? <p className="small" style={{ margin: 0 }}>{t('C’est l’heure : téléchargez la vidéo et la miniature (en haut de la fiche), copiez le texte, publiez dans {name}, puis revenez ici.', { name })}</p>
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

/** Droits d'auteur de l'œuvre : bandeau d'avertissement (protégée ou inconnue) et réglage. */
function RightsBox({ post, onSaved }: { post: Post; onSaved: (p: Post) => void }) {
  const [editing, setEditing] = useState(false)
  const [rights, setRights] = useState<Rights>(post.rights || 'unknown')
  const [note, setNote] = useState(post.rights_note || '')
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
function ReferencesBox({ post, onSaved }: { post: Post; onSaved: (p: Post) => void }) {
  const on = useSession().config?.features?.references === true
  const [keys, setKeys] = useState<RefKey[] | null>(null)
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState<Record<string, string>>({})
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

function EditInline({ item, onDone, onCancel }: { item: Extract<CalendarItem, { kind: 'target' }>; onDone: () => void; onCancel: () => void }) {
  const [when, setWhen] = useState(toLocalInput(new Date(item.scheduled_at)))
  // Texte modifiable (clé `editKey` du registre commun) ; libellé, champ et texte figé : registre du site.
  const key = isPlatform(item.platform) ? platformDef(item.platform).editKey : 'title'
  const edit = cmPlatform(item.platform)?.sheet.edit
  const [text, setText] = useState(String(item.options[key] ?? ''))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const editText = !edit?.locked?.(item.options)
  const save = async () => {
    setBusy(true); setErr('')
    try { await patchTarget(item.id, { scheduled_at: new Date(when).toISOString(), ...(editText ? { options: { [key]: text } } : {}) }); onDone() }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 10 }}>
      <label className="field">{t('Date et heure')}<input className="input" type="datetime-local" value={when} onChange={e => setWhen(e.target.value)} /></label>
      {editText && (
        <label className="field">{edit ? edit.label() : t('Légende')}
          {edit?.input ? <input className="input" value={text} maxLength={edit.input.maxLength} onChange={e => setText(e.target.value)} />
            : <textarea className="textarea" value={text} onChange={e => setText(e.target.value)} />}
        </label>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm" onClick={onCancel}>{t('Annuler')}</button>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={save}>{t('Enregistrer')}</button>
      </div>
    </div>
  )
}

export function PublicationSheet({ g, group, onClose, onChanged }: { g: Group_; group: Group | null; onClose: () => void; onChanged: () => void }) {
  const postId = (g.items.find(i => i.kind === 'target') as Extract<CalendarItem, { kind: 'target' }> | undefined)?.post_id
  const [post, setPost] = useState<Post | null>(null)
  const [asset, setAsset] = useState<Asset | null>(null)
  const [openKey, setOpenKey] = useState<string | null>(() => {
    const f = g.items.find(i => stateOf(i) === 'failed') || (g.items.length === 1 ? g.items[0] : null)
    return f ? `${f.kind}-${f.id}` : null
  })
  const [more, setMore] = useState(false)
  const [playing, setPlaying] = useState(false)
  const mediaBtn = useRef<HTMLButtonElement>(null)
  const viewer = useRef<HTMLDialogElement>(null)
  const viewerClose = useRef<HTMLButtonElement>(null)
  const fullscreen = useRef<Promise<void> | null>(null)
  useEffect(() => {
    if (!postId) return
    getPost(postId).then(p => {
      setPost(p)
      const assetId = (p as Post & { asset_id?: number | null }).asset_id
      if (assetId) getAsset(p.org_id ?? null, assetId).then(setAsset).catch(() => {})
    }).catch(() => {})
  }, [postId])
  const video = g.items.find(i => i.kind === 'video') as Extract<CalendarItem, { kind: 'video' }> | undefined
  // Reels d'essai Instagram : version 1 = la publication d'origine, puis ses variantes (chacune sa vidéo/miniature).
  const trials = g.items.filter(isTrialItem)
    .sort((a, b) => Number((a as { variant_of?: number | null }).variant_of != null) - Number((b as { variant_of?: number | null }).variant_of != null)
      || ((a as { post_id: number }).post_id - (b as { post_id: number }).post_id))
  const common = post?.caption || video?.title || ''
  const title = shortTitle(post?.title || g.title) || t('Sans titre')
  const tags = [...new Set(common.match(HASHTAG) || [])]
  const body = common.replaceAll(HASHTAG, '').replaceAll(/\n{3,}/g, '\n\n').trim()
  const duration = post?.duration_sec ?? video?.duration_sec ?? null
  // Nature : la publication relue (ancienne API sans `kind` : vidéo), sinon le calendrier (post_kind des cibles et des
  // vidéos relevées d'une publication Chapote), sinon la vidéo relevée hors Chapote (miniature ou durée : une vidéo,
  // fetchedKind), sinon inconnue (le registre décide, plateforme vidéo seulement ou non).
  const kinded = g.items.find(i => i.post_kind)
  const kind = post ? (post.kind ?? 'video') : (kinded?.post_kind ?? fetchedKind(video) ?? null)
  const itemCount = post?.item_count ?? kinded?.item_count ?? null
  const thumb = video?.thumbnail_url || asset?.thumbnail || null
  // Miniature choisie (couverture envoyée, image d'une publication image, 1re image d'un carrousel) ; sinon celle de
  // la plateforme. Publication texte : pas d'image (la route répond 404).
  const chosen = postId && kind !== 'text' ? `/api/cm/posts/${postId}/thumbnail` : null
  const [chosenOk, setChosenOk] = useState<boolean | null>(null)
  const poster = chosen && chosenOk !== false ? chosen : thumb
  const preview = mediaPreview({ kind, platform: g.items[0]?.platform, thumb: poster, text: post?.caption || post?.title || video?.title || g.title, itemCount })
  const badge = preview.badge ? t(preview.badge, { n: itemCount ?? '' }) : ''
  // Image introuvable (fichier effacé du serveur après publication, pas de miniature de la plateforme) : début du
  // texte, sinon logo de la plateforme (comme l'app), jamais une case vide.
  const look = preview.look === 'image' && !poster ? (preview.excerpt ? 'text' : 'logo') : preview.look
  const isVideo = look === 'video'
  const stream = isVideo ? asset?.stream || (post?.status === 'READY' ? `/api/cm/posts/${post.id}/video` : null) : null
  const openPlayer = () => {
    if (!isVideo) {
      // Image : en grand ; vidéo relevée sans image locale : sur la plateforme.
      if (look === 'image' && poster) setPlaying(true)
      else if (video?.url) window.open(video.url, '_blank', 'noopener')
      return
    }
    if (!stream) { if (video?.url) window.open(video.url, '_blank', 'noopener'); return }
    setPlaying(true)
    const req = document.documentElement.requestFullscreen?.()
    if (!req) return
    fullscreen.current = req
    req.catch(() => {}).finally(() => { if (fullscreen.current === req) fullscreen.current = null })
  }
  const closePlayer = () => {
    setPlaying(false)
    if (fullscreen.current) fullscreen.current.then(() => document.fullscreenElement && document.exitFullscreen()).catch(() => {})
    else if (document.fullscreenElement) document.exitFullscreen().catch(() => {})
    // La visionneuse modale rend la fiche inerte tant qu'elle est ouverte : la fermer avant de rendre le focus.
    viewer.current?.close()
    mediaBtn.current?.focus()
  }
  // Le plein écran met <html> dans la couche du dessus : la visionneuse ne s'ouvre qu'après lui pour rester par-dessus.
  useEffect(() => {
    if (!playing) return
    // showModal() donne le focus à la vidéo, premier élément focalisable : le ✕ le reprend.
    const show = () => { const d = viewer.current; if (d?.isConnected && !d.open) { d.showModal(); viewerClose.current?.focus() } }
    if (fullscreen.current) fullscreen.current.then(show, show)
    else show()
  }, [playing])
  // En plein écran, Échap est pris par le navigateur pour en sortir, sans keydown ni cancel pour la page : la
  // visionneuse se ferme avec le plein écran.
  useEffect(() => {
    if (!playing) return
    const onChange = () => { if (!document.fullscreenElement) { setPlaying(false); viewer.current?.close(); mediaBtn.current?.focus() } }
    document.addEventListener('fullscreenchange', onChange)
    return () => document.removeEventListener('fullscreenchange', onChange)
  }, [playing])
  const fiche = g.items.find(i => i.kind === 'video')
  const posterImg = poster && <img src={poster} alt={isVideo ? t('Miniature') : t('Image')} className="pub-poster" fetchPriority="high"
                                   onLoad={() => { if (poster === chosen) setChosenOk(true) }} onError={() => { if (poster === chosen) setChosenOk(false) }} />
  const badgeEl = badge && <span className="pub-badge" aria-hidden="true">{badge}</span>
  return (
    <Sheet title={<span className="sr-only">{t('Publication')}</span>} onClose={onClose}>
      <div className="pub" style={group ? { ['--gcolor' as string]: `var(--g-${group.color || 'slate'})` } : undefined}>
        {group && <span className="pub-stripe" aria-hidden="true" />}
        <div className="pub-head">
          {/* Média en tête selon la nature : vidéo (lecture), image (en grand, sans bouton lecture), texte (début du
              texte), rien (logo de la plateforme). Jamais d'icône vidéo pour une image ou un texte. */}
          {isVideo ? (
            <button ref={mediaBtn} type="button" className="pub-media" aria-label={stream ? t('Lire la vidéo en plein écran') : video?.url ? t('Voir la vidéo sur la plateforme') : t('Aperçu indisponible')}
                    onClick={openPlayer}>
              {posterImg}
              {(stream || video?.url) && <span className="pub-play" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="#fff"><path d="M8 5v14l11-7z" /></svg></span>}
            </button>
          ) : look === 'image' ? (
            <button ref={mediaBtn} type="button" className="pub-media pub-image" aria-label={t('Voir l’image en grand')} onClick={openPlayer}>
              {posterImg}{badgeEl}
            </button>
          ) : look === 'text' ? (
            <div className="pub-media pub-text" aria-hidden="true"><span className="pub-text-in">{preview.excerpt}</span>{badgeEl}</div>
          ) : video?.url ? (
            <button type="button" className="pub-media pub-logo" aria-label={t('Voir sur {platform}', { platform: PLATFORM_LABEL[video.platform] })} onClick={openPlayer}>
              <PlatformLogo platform={video.platform} size={36} />
            </button>
          ) : (
            <div className="pub-media pub-logo" aria-hidden="true">{g.items[0] && <PlatformLogo platform={g.items[0].platform} size={36} />}</div>
          )}
          {playing && (stream || (!isVideo && poster)) && createPortal(
            <dialog ref={viewer} className="vfull" aria-label={stream ? t('Vidéo') : t('Image')} onClick={stream ? undefined : closePlayer}
                    onCancel={e => { e.preventDefault(); closePlayer() }}>
              {stream ? <video src={stream} poster={poster || undefined} controls autoPlay playsInline />
                : <img src={poster || undefined} alt={title} fetchPriority="high" />}
              <button ref={viewerClose} type="button" className="vfull-x" aria-label={t('Fermer')} onClick={closePlayer}><Icon name="close" size={22} /></button>
            </dialog>, document.body)}
          <div className="col" style={{ gap: 6, minWidth: 0 }}>
            {group && <span className="row-nw tiny strong" style={{ gap: 6 }}><GroupAvatar group={group} />{group.name}</span>}
            <h2 className="pub-title">{title}</h2>
            <span className="small muted">{fmtDateTime(g.at)}{duration && isVideo ? ` · ${fmtDuration(duration)}` : ''}{badge ? ` · ${badge}` : ''}</span>
            {fiche && <Link className="linkbtn" to={`/videos/${fiche.id}`}>{t('Fiche vidéo : stats et commentaires')}</Link>}
            {asset?.folder_url && <a className="linkbtn muted" href={asset.folder_url} target="_blank" rel="noreferrer">{t('Dossier Drive')}</a>}
          </div>
        </div>
        {isVideo ? (
          <div className="row-nw" style={{ gap: 8 }}>
            {post?.status === 'READY'
              ? <a className="btn btn-sm" style={{ flex: 1 }} href={`/api/cm/posts/${post.id}/video`} download><Icon name="download" />{t('Télécharger la vidéo')}</a>
              : <button type="button" className="btn btn-sm" style={{ flex: 1 }} disabled><Icon name="download" />{t('Télécharger la vidéo')}</button>}
            {chosen && chosenOk
              ? <a className="btn btn-sm" style={{ flex: 1 }} href={chosen} download><Icon name="download" />{t('Télécharger la miniature')}</a>
              : thumb
                ? <a className="btn btn-sm" style={{ flex: 1 }} href={thumb} target="_blank" rel="noreferrer" download><Icon name="download" />{t('Télécharger la miniature')}</a>
                : <button type="button" className="btn btn-sm" style={{ flex: 1 }} disabled><Icon name="download" />{t('Télécharger la miniature')}</button>}
          </div>
        ) : look === 'image' && poster ? (
          // Image, carrousel : un seul téléchargement (l'image, ou la 1re du carrousel). Texte : rien à télécharger.
          <div className="row-nw" style={{ gap: 8 }}>
            <a className="btn btn-sm" style={{ flex: 1 }} href={poster} {...(poster === chosen ? {} : { target: '_blank', rel: 'noreferrer' })} download>
              <Icon name="download" />{t('Télécharger l’image')}
            </a>
          </div>
        ) : null}

        <TrialCompare group={g} />
        {post && <RightsBox post={post} onSaved={p => { setPost(p); onChanged() }} />}
        {post && <ReferencesBox post={post} onSaved={p => { setPost(p); onChanged() }} />}

        {((body && shortTitle(body) !== title) || tags.length > 0) && (
          <section className="col" style={{ gap: 6 }} aria-labelledby="pub-common">
            <h3 id="pub-common" className="rx-h">{t('Commun à toutes les plateformes')}</h3>
            {body && shortTitle(body) !== title && <p className={`small${more ? '' : ' clamp3'}`} style={{ margin: 0, whiteSpace: 'pre-wrap', color: 'var(--text-2, inherit)' }}>{body}</p>}
            {body.length > 180 && <button type="button" className="linkbtn" style={{ alignSelf: 'flex-start', minHeight: 32 }} onClick={() => setMore(m => !m)}>{more ? t('Voir moins') : t('Voir plus')}</button>}
            {tags.length > 0 && <div className="tags-line" aria-label={t('Hashtags')}>{tags.map(tag => <span key={tag} className="chip chip-sm">{tag}</span>)}</div>}
          </section>
        )}

        <section className="col" style={{ gap: 10 }} aria-labelledby="pub-plats">
          <h3 id="pub-plats" className="rx-h">{t('Plateformes')}</h3>
          {g.items.map(i => {
            const k = `${i.kind}-${i.id}`
            const n = trials.indexOf(i)
            return <PlatformCard key={k} item={i} common={common} open={openKey === k} onToggle={() => setOpenKey(openKey === k ? null : k)} onChanged={onChanged} targets={post?.targets} kind={kind}
              trial={n >= 0 ? { n: n + 1, total: trials.length } : undefined} />
          })}
        </section>
        <p className="tiny muted" style={{ margin: 0 }}>{t('Trait plein : publiée · pointillé : programmée · rouge : échec.')}</p>
      </div>
    </Sheet>
  )
}
