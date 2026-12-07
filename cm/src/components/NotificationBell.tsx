// Cloche de l'en-tête : les notifications du site (vidéo publiée, échec, à terminer dans TikTok, commentaires,
// messages privés, stockage, compte à reconnecter, vidéos à valider, invitation, nouvelle connexion, message d'une
// règle de mot-clé non envoyé), les mêmes que sur le téléphone. Pastille : non lues encore ouvertes que la personne
// veut voir (ce qu'elle a coupé reste dans l'historique ; une ligne résolue ou expirée y reste grisée).
// Relue toutes les 60 s, au retour sur l'onglet et quand une notification du navigateur arrive. Clic : ouvre la
// page et marque lue. En bas : « Régler les notifications » (Réglages → Notifications).
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useNavigate } from 'react-router-dom'
import { ALL, getPosts, PLATFORM_LABEL, PLATFORMS, type Platform } from '../api'
import { CM_PLATFORMS, platformsWhere, upgradeOf } from '../platforms'
import { getNotifications, readNotifications, type Notif, type NotifKind } from '../api/notifications'
import { type ManagedAccount } from '../api/comptes'
import { canReconnectAccount } from '../pages/accounts-logic'
import { notifLinks } from '../core/notifications'
import { APPS } from '../core/apps.ts'
import { useSession } from '../session'
import { ReconnectDialog } from './ReconnectDialog'
import { fmtAgo } from '../format'
import { t } from '../i18n'
import { pushPermission, pushWorker } from '../webpush'
import { PlatformLogo } from './PlatformLogo'
import { Icon, type IconName } from './ui'

const REFRESH_MS = 60_000
const KIND_ICON: Record<NotifKind, IconName> = {
  published: 'check', failed: 'info', draft: 'edit', manual: 'clock', comments: 'comment', messages: 'comment', storage: 'folder', reconnect: 'link',
  drafts_ready: 'video', new_login: 'shield', invitation: 'users', beta_signup: 'users', protocut: 'video', chain: 'bolt',
  keyword_blocked: 'info',
}
const FALLBACK: Record<NotifKind, string> = {
  published: '/planning', failed: '/planning', draft: '/planning', manual: '/planning', comments: '/commentaires',
  messages: '/commentaires?vue=messages', storage: '/reglages/stockage', reconnect: '/comptes',
  drafts_ready: '/brouillons', new_login: '/reglages/securite#appareils', invitation: '/partage', beta_signup: '/admin/utilisateurs/attente', protocut: APPS.clip.siteHome,
  chain: '/chain', keyword_blocked: '/commentaires?vue=keyword',
}
const linkOf = (n: Notif) => (n.data?.link && n.data.link.startsWith('/') && !n.data.link.startsWith('//') ? n.data.link : FALLBACK[n.kind] || '/planning')

export function NotificationBell() {
  const nav = useNavigate()
  const [items, setItems] = useState<Notif[] | null>(null)
  const [unread, setUnread] = useState(0)
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState<{ top: number; right: number }>({ top: 64, right: 8 })
  const btn = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)

  const load = useCallback(() => {
    getNotifications().then(r => { setItems(r.items); setUnread(r.unread) }).catch(() => {})
  }, [])

  useEffect(() => {
    load()
    const every = setInterval(() => { if (document.visibilityState === 'visible') load() }, REFRESH_MS)
    const back = () => { if (document.visibilityState === 'visible') load() }
    document.addEventListener('visibilitychange', back)
    // Messages du service worker : notification reçue (relire), clic sur une notification (ouvrir la page).
    const fromWorker = (e: MessageEvent) => {
      if (e.data?.type === 'cm-notification') load()
      if (e.data?.type === 'cm-open' && typeof e.data.url === 'string' && e.data.url.startsWith('/') && !e.data.url.startsWith('//')) {
        nav(e.data.url)
        load()
      }
    }
    const sw = 'serviceWorker' in navigator ? navigator.serviceWorker : null
    sw?.addEventListener('message', fromWorker)
    // Notifications déjà acceptées : le service worker reste à jour.
    if (pushPermission() === 'granted') pushWorker()
    return () => { clearInterval(every); document.removeEventListener('visibilitychange', back); sw?.removeEventListener('message', fromWorker) }
  }, [load, nav])

  // Panneau sous le bouton, collé à droite, jamais plus large que l'écran (390 px compris).
  useLayoutEffect(() => {
    if (!open) return
    const place = () => {
      const r = btn.current?.getBoundingClientRect()
      if (!r) return
      // Largeur du panneau : min(400 px, écran - 16 px) (styles.css .notif-pop) ; jamais coupé à gauche.
      const w = Math.min(400, window.innerWidth - 16)
      setPos({ top: Math.round(r.bottom + 8), right: Math.max(8, Math.min(Math.round(window.innerWidth - r.right), window.innerWidth - w - 8)) })
    }
    place()
    window.addEventListener('resize', place)
    return () => window.removeEventListener('resize', place)
  }, [open])

  useEffect(() => {
    if (!open) return
    load()
    panel.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); btn.current?.focus() } }
    const onDown = (e: MouseEvent | TouchEvent) => {
      const el = e.target as Node
      if (!panel.current?.contains(el) && !btn.current?.contains(el)) setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('touchstart', onDown)
    return () => { document.removeEventListener('keydown', onKey); document.removeEventListener('mousedown', onDown); document.removeEventListener('touchstart', onDown) }
  }, [open, load])

  const markRead = (ids?: number[]) => {
    setItems(list => (list || []).map(n => (!ids || ids.includes(n.id) ? { ...n, read: true } : n)))
    // Une ligne résolue ou expirée n'est jamais comptée par le serveur (`closed_at IS NULL`) : elle ne décompte rien.
    setUnread(u => (ids ? Math.max(0, u - (items || []).filter(n => ids.includes(n.id) && !n.read && (n.state ?? 'open') === 'open').length) : 0))
    readNotifications(ids).then(r => setUnread(r.unread)).catch(() => {})
  }
  // Compte à reconnecter / nouvelles permissions : une fenêtre (reconnecter tout de suite ou aller aux Comptes).
  const [reco, setReco] = useState<{ platform: Platform; accountId: number } | null>(null)
  const openOne = (n: Notif) => {
    if (!n.read) markRead([n.id])
    setOpen(false)
    const p = n.data?.platform as Platform | undefined, id = Number(n.data?.account_id)
    if (n.kind === 'reconnect' && p && PLATFORMS.includes(p) && id) { setReco({ platform: p, accountId: id }); return }
    nav(linkOf(n))
  }
  const followLink = (n: Notif, external: boolean) => {
    if (!n.read) markRead([n.id])
    if (!external) setOpen(false)
  }

  // « À faire » : ce qui attend une action maintenant, même arrivé avant la cloche (vidéos à terminer dans
  // TikTok, comptes à reconnecter ou à activer). Relu à chaque ouverture.
  const { accounts } = useSession()
  const [drafts, setDrafts] = useState(0)
  const [byHand, setByHand] = useState(0)
  useEffect(() => {
    if (!open) return
    // « action » : échecs, brouillons TikTok et publications à faire à la main (Administration → Diffusion).
    getPosts(ALL, new Date(Date.now() - 30 * 864e5), new Date(Date.now() + 864e5), { status: 'action', limit: 200 })
      .then(ps => {
        setDrafts(ps.reduce((n, p) => n + p.targets.filter(x => x.status === 'INBOX').length, 0))
        setByHand(ps.reduce((n, p) => n + p.targets.filter(x => x.status === 'MANUAL').length, 0))
      }).catch(() => {})
  }, [open])
  const todo: { key: string; icon: IconName; platform?: Platform; title: string; text: string; go: () => void }[] = []
  // Brouillons à terminer dans l'app de la plateforme (cibles INBOX, envoi en brouillon) : capacité `inboxDrafts` du
  // registre commun (TikTok seul ; avec une deuxième plateforme, compter les cibles INBOX par plateforme).
  const draftsP = platformsWhere(d => d.inboxDrafts)[0], draftsText = draftsP ? CM_PLATFORMS[draftsP].drafts : undefined
  if (drafts && draftsP && draftsText) todo.push({ key: 'drafts', icon: 'clock', platform: draftsP, title: draftsText.title(drafts),
    text: draftsText.text(), go: () => { setOpen(false); nav('/planning') } })
  if (byHand) todo.push({ key: 'manual', icon: 'clock', title: byHand > 1 ? t('{n} vidéos à publier à la main', { n: byHand }) : t('1 vidéo à publier à la main'),
    text: t('Téléchargez la vidéo et sa miniature, copiez le texte, publiez, puis « Publié dans l’app ».'), go: () => { setOpen(false); nav('/planning') } })
  // Seulement les comptes que la personne peut reconnecter (même règle que la connexion côté serveur) : un compte
  // partagé avec elle se reconnecte chez son propriétaire, rien à faire ici.
  for (const a of accounts) {
    if (!canReconnectAccount(a as ManagedAccount)) continue
    if (a.needs_reconnect) todo.push({ key: `r${a.platform}${a.id}`, icon: 'link', platform: a.platform, title: t('{platform} à reconnecter', { platform: PLATFORM_LABEL[a.platform] }),
      text: `${a.name || ''} · ${t('les publications sur ce compte sont en pause')}`, go: () => { setOpen(false); setReco({ platform: a.platform, accountId: a.id }) } })
    else if ((a.missing_scopes?.length ?? 0) > 0) todo.push({ key: `u${a.platform}${a.id}`, icon: 'link', platform: a.platform,
      title: upgradeOf(a.platform).title(),
      text: `${a.name || ''} · ${upgradeOf(a.platform).short()}`,
      go: () => { setOpen(false); setReco({ platform: a.platform, accountId: a.id }) } })
  }

  const label = unread ? (unread > 1 ? t('Notifications ({n} non lues)', { n: unread }) : t('Notifications (1 non lue)')) : t('Notifications')
  return (
    <>
      <button ref={btn} type="button" className="btn btn-ghost icon-btn" style={{ position: 'relative' }} aria-label={label} title={label}
              aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? 'notif-panel' : undefined} onClick={() => setOpen(o => !o)}>
        <Icon name="bell" />
        {unread > 0 && <span className="nav-badge" style={{ position: 'absolute', top: 2, right: 0, transform: 'scale(.8)' }} aria-hidden="true">{unread > 99 ? '99+' : unread}</span>}
      </button>
      {open && createPortal(
        <>
        {/* Sur téléphone, la cloche s'ouvre en volet du bas : un voile assombrit la page dessous (styles.css). */}
        <div className="notif-scrim" aria-hidden="true" />
        <div ref={panel} id="notif-panel" className="notif-pop" role="dialog" aria-labelledby="notif-title" tabIndex={-1}
             style={{ top: pos.top, right: pos.right }}>
          <div className="notif-head">
            <h2 id="notif-title">{t('Notifications')}</h2>
            <button type="button" className="btn btn-sm btn-ghost" disabled={!unread} onClick={() => markRead()}>{t('Tout marquer comme lu')}</button>
          </div>
          {/* Corps qui défile seul : l'en-tête et le lien « Régler les notifications » restent toujours visibles. */}
          <div className="notif-body">
          {todo.length > 0 && (
            <section className="notif-todo" aria-label={t('À faire')}>
              <h3 className="gearmenu-title">{t('À faire')}</h3>
              {todo.map(x => (
                <button key={x.key} type="button" className="notif-item" onClick={x.go}>
                  <span className="notif-ico" aria-hidden="true">{x.platform ? <PlatformLogo platform={x.platform} size={20} /> : <Icon name={x.icon} size={18} />}</span>
                  <span className="notif-txt"><span className="strong">{x.title}</span><span className="small muted clamp2">{x.text}</span></span>
                  <Icon name="right" size={16} />
                </button>
              ))}
            </section>
          )}
          {todo.length > 0 && <h3 className="gearmenu-title notif-section">{t('Historique')}</h3>}
          {items == null ? <p className="small muted notif-empty" role="status">{t('Chargement…')}</p>
            : items.length === 0 ? <p className="small muted notif-empty">{t('Aucune notification pour l’instant.')}</p>
            : (
              <ul className="notif-list">
                {items.map(n => {
                  const platform = PLATFORMS.find(p => p === n.data?.platform)
                  const closed = n.state === 'resolved' ? t('Résolue') : n.state === 'expired' ? t('Expirée') : null
                  const links = notifLinks(n.data)
                  // Ligne fermée : jamais marquée non lue, « Tout marquer comme lu » (désactivé sans non-lue) ne pourrait pas l'effacer.
                  const unreadMark = !n.read && !closed
                  return (
                    <li key={n.id} className={closed ? 'notif-closed' : undefined}>
                      <button type="button" className={`notif-item${unreadMark ? ' unread' : ''}`} onClick={() => openOne(n)}>
                        <span className="notif-ico" aria-hidden="true">
                          {platform ? <PlatformLogo platform={platform} size={20} /> : <Icon name={KIND_ICON[n.kind] || 'bell'} size={18} />}
                        </span>
                        <span className="notif-txt">
                          <span className="strong">{n.title}{unreadMark && <span className="sr-only"> {t('(non lue)')}</span>}</span>
                          {n.body && <span className="small muted clamp2">{n.body}</span>}
                          <span className="tiny muted">
                            {fmtAgo(n.created_at)}
                            {closed && <span className="notif-state">{closed}</span>}
                          </span>
                        </span>
                        {unreadMark && <span className="notif-dot" aria-hidden="true" />}
                      </button>
                      {/* Liens hors du bouton de la ligne : un lien dans un bouton est invalide, et leur clic n'ouvre pas la ligne. */}
                      {links.length > 0 && (
                        <div className="notif-links">
                          {links.map((l, i) => l.external
                            ? <a key={i} href={l.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm btn-ghost" onClick={() => followLink(n, true)}>
                                {l.label}<Icon name="external" size={14} />
                              </a>
                            : <Link key={i} to={l.url} className="btn btn-sm btn-ghost" onClick={() => followLink(n, false)}>{l.label}</Link>)}
                        </div>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
          <Link to="/reglages/notifications" className="notif-foot small" onClick={() => setOpen(false)}>{t('Régler les notifications')}</Link>
        </div>
        </>,
        document.body,
      )}
      {reco && <ReconnectDialog platform={reco.platform} accountId={reco.accountId} onClose={() => setReco(null)} />}
    </>
  )
}
