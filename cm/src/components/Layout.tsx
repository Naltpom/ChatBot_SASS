// Coque de l'application, alignée sur l'app mobile : Planning (page d'accueil), Commentaires, « + », Stats,
// Bibliothèque ; Comptes et Réglages en haut à droite. Pages de suivi (Planning, Stats, Vidéos,
// Commentaires, À valider) : barre de filtres (Tous, groupes, comptes). Pas d'« espaces » visibles.
// Mobile : onglets en bas comme l'app ; ordinateur : barre latérale.
import { StorageGate } from './Storage'
import { Component, Suspense, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useRole, useSession } from '../session'
import { getProposalCount, getUnread, PLATFORM_LABEL, type Account, type Group } from '../api'
import { assistantEnabled, openAssistant } from './ChapoteAssistant'
import { PlatformLogo } from './PlatformLogo'
import { useDesktop } from '../hooks'
import { AccountPicker, accKey, usePins, type PinKey } from './AccountPicker'
import { NotificationBell } from './NotificationBell'
import { Avatar, Brand, GroupDot, Icon, Sheet, type IconName } from './ui'
import { t } from '../i18n'

// Pages « suivi » : filtrées par la barre de comptes. Pages « gestion » : tout l'espace.
// Mêmes onglets que l'app mobile, dans le même ordre (« + » au centre sur téléphone).
// Barre du bas (téléphone) : Planning · Stats · « + » · Commentaires (compteur) · Assistant.
// Le reste (Bibliothèque, comptes, partage, notifications, réglages) est rangé dans le menu de la roue crantée.
const NAV: { to: string; label: string; icon: IconName; also?: string[] }[] = [
  { to: '/planning', label: 'Planning', icon: 'calendar' },
  { to: '/stats', label: 'Stats', icon: 'chart', also: ['/videos'] },
  { to: '/commentaires', label: 'Commentaires', icon: 'comment' },
]
const MANAGE: { to: string; label: string; icon: IconName }[] = [
  { to: '/bibliotheque', label: 'Bibliothèque', icon: 'folder' },
  { to: '/comptes', label: 'Comptes', icon: 'users' },
  { to: '/partage', label: 'Partage', icon: 'share' },
  { to: '/reglages', label: 'Réglages', icon: 'settings' },
]
/** Menu de la roue crantée : trois blocs, du plus utilisé au moins utilisé. */
const MENU: { title: string; items: { to: string; label: string; hint: string; icon: IconName; badge?: 'drafts' | 'invitations' }[] }[] = [
  { title: 'Contenu', items: [
    { to: '/bibliotheque', label: 'Bibliothèque', hint: 'Vidéos, couvertures, stockage Drive', icon: 'folder' },
    { to: '/a-valider', label: 'À valider', hint: 'Brouillons proposés par l’équipe', icon: 'check', badge: 'drafts' },
  ] },
  { title: 'Comptes', items: [
    { to: '/comptes', label: 'Comptes connectés', hint: 'TikTok, Instagram, YouTube, groupes', icon: 'users' },
    { to: '/partage', label: 'Partage', hint: 'Équipe, invitations, accès', icon: 'share', badge: 'invitations' },
  ] },
  { title: 'Préférences', items: [
    { to: '/reglages#notifications', label: 'Notifications', hint: 'Sur ce navigateur, par type et par compte', icon: 'bell' },
    { to: '/reglages', label: 'Réglages', hint: 'Apparence, langue, sécurité, compte', icon: 'settings' },
  ] },
]
const TITLES: [string, string][] = [['/a-valider', 'À valider'], ['/videos', 'Stats'], ['/reglages', 'Réglages']]
const FILTERED = (path: string) => ['/planning', '/a-valider', '/stats', '/videos', '/commentaires'].some(p => path.startsWith(p))
const isOn = (path: string, n: { to: string; also?: string[] }) => [n.to, ...(n.also || [])].some(p => path.startsWith(p))

/** Barre de filtres des pages de suivi : « Tous » (mes comptes + les groupes partagés avec moi), vos
 *  épinglés, vos derniers choix, et « Choisir… » (recherche, onglets Groupes / Comptes). Les groupes
 *  se cumulent (plusieurs à la fois) ; un compte s'affiche seul. Toujours une seule ligne. */
function ScopeBar() {
  const { groups, picked, toggleGroup, setGroup, accounts, account, setAccount, ownerOf } = useSession()
  const desktop = useDesktop()
  const { pins, recent, togglePin, touch } = usePins('all')
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open || !desktop) return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open, desktop])
  if (accounts.length < 2 && !groups.length) return null

  const isOn = (k: PinKey) => (k.startsWith('a:') ? account === k.slice(2) : !account && picked.includes(Number(k.slice(2))))
  const all = !account && !picked.length
  type Item = { k: PinKey; g: Group; a?: undefined } | { k: PinKey; a: Account; g?: undefined }
  const resolve = (k: PinKey): Item | null => {
    if (k.startsWith('g:')) { const g = groups.find(x => x.id === Number(k.slice(2))); return g ? { k, g } : null }
    const a = accounts.find(x => accKey(x) === k.slice(2)); return a ? { k, a } : null
  }
  const current: PinKey[] = account ? [`a:${account}`] : picked.map(id => `g:${id}` as PinKey)
  const shown: PinKey[] = []
  for (const k of [...pins, ...recent.filter(r => !pins.includes(r)).slice(0, 3), ...current]) {
    if (!shown.includes(k) && resolve(k)) shown.push(k)
  }
  const pick = (v: { group: number | null; account: string | null }) => {
    if (v.account) { setAccount(account === v.account ? null : v.account); touch(`a:${v.account}`); setOpen(false) }
    else if (v.group != null) { toggleGroup(v.group); touch(`g:${v.group}`) }
    else { setGroup(null); setAccount(null); setOpen(false) }
  }
  const label = account ? null : picked.length > 1 ? t('{n} groupes', { n: picked.length }) : null
  const picker = (
    <AccountPicker mode="single" accounts={accounts} groups={groups} pins={pins} onTogglePin={togglePin} ownerOf={ownerOf}
                   value={{ group: null, account, groups: picked }} onPick={pick}
                   initialTab={account || !groups.length ? 'accounts' : 'groups'}
                   footer={<p className="tiny muted" style={{ margin: 0 }}>{t('Cochez plusieurs groupes pour les voir ensemble, ou un compte pour le voir seul.')}</p>} />
  )
  return (
    <div className="scopebar" ref={box} onKeyDown={e => { if (e.key === 'Escape' && open) { setOpen(false) } }}>
      <div className="scopebar-in" role="toolbar" aria-label={t('Filtrer par groupe ou compte')}
           onWheel={e => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) e.currentTarget.scrollLeft += e.deltaY }}>
        <button type="button" className="fchip" aria-pressed={all} onClick={() => pick({ group: null, account: null })}
                title={t('Mes comptes et les groupes partagés avec moi')}>
          {t('Tous')} <span className="fchip-n">{accounts.length}</span>
        </button>
        {shown.map(k => {
          const r = resolve(k)!
          const on = isOn(k)
          const owner = ownerOf(r.g || r.a!)
          return r.g ? (
            <button key={k} type="button" className="fchip" aria-pressed={on} onClick={() => pick({ group: r.g.id, account: null })}
                    title={`${r.g.accounts.length > 1 ? t('Groupe · {n} comptes', { n: r.g.accounts.length }) : t('Groupe · {n} compte', { n: r.g.accounts.length })}${owner ? t(' · partagé par {owner}', { owner }) : ''}`}>
              <GroupDot color={r.g.color} />{r.g.name}{pins.includes(k) && <span className="sr-only"> {t('(épinglé)')}</span>}
            </button>
          ) : (
            <button key={k} type="button" className="fchip fchip-acc" aria-pressed={on} onClick={() => pick({ group: null, account: accKey(r.a) })}
                    title={`${PLATFORM_LABEL[r.a.platform]}${owner ? t(' · de {owner}', { owner }) : ''}`}>
              <span className="fchip-av"><Avatar src={r.a.avatar_url} name={r.a.name} size="sm" /><PlatformLogo platform={r.a.platform} size={12} /></span>
              {r.a.name || PLATFORM_LABEL[r.a.platform]}
            </button>
          )
        })}
        <button type="button" className="fchip fchip-more" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(o => !o)}>
          <Icon name="search" size={16} />{label || t('Choisir…')}
        </button>
      </div>
      {open && desktop && <div className="scope-pop" role="dialog" aria-label={t('Choisir les groupes ou le compte affichés')}>{picker}</div>}
      {open && !desktop && <Sheet title={t('Groupes et comptes affichés')} onClose={() => setOpen(false)}>{picker}</Sheet>}
    </div>
  )
}

/** Contenu du menu de la roue crantée (popover sur ordinateur, panneau sur téléphone). */
function MenuList({ drafts, invitations, onPick }: { drafts: number; invitations: number; onPick: () => void }) {
  return (
    <nav className="gearmenu" aria-label={t('Menu')}>
      {MENU.map(g => (
        <section key={g.title} className="gearmenu-group" aria-label={t(g.title)}>
          <h3 className="gearmenu-title">{t(g.title)}</h3>
          {g.items.map(it => {
            const n = it.badge === 'drafts' ? drafts : it.badge === 'invitations' ? invitations : 0
            return (
              <Link key={it.to} to={it.to} className="gearmenu-item" onClick={onPick}>
                <span className="gearmenu-ic"><Icon name={it.icon} size={18} /></span>
                <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
                  <span className="strong">{t(it.label)}</span>
                  <span className="tiny muted ellipsis">{t(it.hint)}</span>
                </span>
                {n > 0 && <span className="nav-badge">{n > 99 ? '99+' : n}</span>}
              </Link>
            )
          })}
        </section>
      ))}
    </nav>
  )
}

/** En haut à droite : notifications (cloche) et menu (roue crantée ; pastille : brouillons à valider + invitations). */
function HeaderActions({ drafts, invitations }: { drafts: number; invitations: number }) {
  const desktop = useDesktop()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLSpanElement>(null)
  const { pathname } = useLocation()
  useEffect(() => { setOpen(false) }, [pathname])
  useEffect(() => {
    if (!open || !desktop) return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open, desktop])
  const badge = drafts + invitations
  return (
    <span className="row-nw" style={{ gap: 2, position: 'relative' }} ref={box}>
      <NotificationBell />
      <button type="button" className="btn btn-ghost icon-btn" style={{ position: 'relative' }} aria-haspopup="menu" aria-expanded={open}
              aria-label={badge ? t('Menu ({n} à voir)', { n: badge }) : t('Menu')} title={t('Menu')} onClick={() => setOpen(o => !o)}>
        <Icon name="settings" />
        {badge > 0 && <span className="nav-badge" style={{ position: 'absolute', top: 2, right: 0, transform: 'scale(.8)' }} aria-hidden="true">{badge > 99 ? '99+' : badge}</span>}
      </button>
      {open && desktop && <div className="menu-pop gearmenu-pop"><MenuList drafts={drafts} invitations={invitations} onPick={() => setOpen(false)} /></div>}
      {open && !desktop && <Sheet title={t('Menu')} onClose={() => setOpen(false)}><MenuList drafts={drafts} invitations={invitations} onPick={() => setOpen(false)} /></Sheet>}
    </span>
  )
}

/** Compteur de l'onglet Commentaires : commentaires à traiter + messages privés non lus (relu toutes les 60 s,
 *  au retour sur l'onglet et à chaque notification reçue). */
function useUnread(pathname: string) {
  const [n, setN] = useState(0)
  useEffect(() => {
    let alive = true
    const load = () => { if (!document.hidden) getUnread().then(r => { if (alive) setN(r.total) }).catch(() => {}) }
    load()
    const timer = window.setInterval(load, 60000)
    const onMsg = (e: MessageEvent) => { if (e.data?.type === 'cm-notification') load() }
    document.addEventListener('visibilitychange', load)
    navigator.serviceWorker?.addEventListener?.('message', onMsg)
    return () => { alive = false; window.clearInterval(timer); document.removeEventListener('visibilitychange', load); navigator.serviceWorker?.removeEventListener?.('message', onMsg) }
  }, [pathname])
  return n
}

const Count = ({ n, label }: { n: number; label: string }) =>
  n > 0 ? <span className="tab-count" aria-label={label}>{n > 99 ? '99+' : n}</span> : null

/** Une page qui ne charge pas (ex. ancienne version après une mise en ligne) : message clair, pas d'écran blanc. */
class PageBoundary extends Component<{ children: ReactNode; path: string }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidUpdate(prev: { path: string }) { if (prev.path !== this.props.path && this.state.failed) this.setState({ failed: false }) }
  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="card col" role="alert" style={{ gap: 10, alignItems: 'flex-start' }}>
        <h2 style={{ margin: 0 }}>{t('Nouvelle version disponible')}</h2>
        <p className="small muted" style={{ margin: 0 }}>{t('Chapote CM vient d’être mis à jour. Rechargez la page pour continuer.')}</p>
        <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>{t('Recharger')}</button>
      </div>
    )
  }
}

export default function Layout({ fallback }: { fallback?: ReactNode }) {
  const { pathname } = useLocation()
  const { invitations, me, signOut } = useSession()
  const { canEdit } = useRole()
  const composing = pathname === '/nouvelle'
  const filtered = FILTERED(pathname)
  const rawTitle = composing ? 'Nouvelle publication'
    : TITLES.find(([p]) => pathname.startsWith(p))?.[1] || [...NAV, ...MANAGE].find(n => pathname.startsWith(n.to))?.label
  const title = rawTitle ? t(rawTitle) : rawTitle
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  // Brouillons à valider (pastille ; onglet caché s'il n'y en a aucun pour ce qui est affiché) : relu à chaque changement de page.
  const [drafts, setDrafts] = useState<number | null>(null)
  const { scope } = useSession()
  useEffect(() => { getProposalCount(scope).then(r => setDrafts(r.open)).catch(() => setDrafts(0)) }, [scope, pathname])
  const unread = useUnread(pathname)
  const unreadLabel = unread > 1 ? t('{n} commentaires ou messages non lus', { n: unread }) : t('{n} commentaire ou message non lu', { n: unread })
  // L'assistant s'ouvre depuis la navigation : plus de bulle flottante dans l'application.
  useEffect(() => {
    if (!assistantEnabled) return
    document.documentElement.classList.add('assistant-in-nav')
    return () => document.documentElement.classList.remove('assistant-in-nav')
  }, [])

  return (
    <div className="app">
      <a href="#contenu" className="skip">{t('Aller au contenu')}</a>
      <aside className="sidebar" aria-label={t('Navigation')}>
        <Brand to="/planning" />
        <Link to="/nouvelle" className="btn btn-primary btn-block" style={{ margin: '8px 0 10px' }}><Icon name="plus" />{t('Nouvelle publication')}</Link>
        <nav className="side-nav" aria-label={t('Navigation principale')}>
          {NAV.map(n => (
            <NavLink key={n.to} to={n.to} className={() => (isOn(pathname, n) ? 'active' : '')}><Icon name={n.icon} />{t(n.label)}
              {n.to === '/commentaires' && unread > 0 && <span className="nav-badge" aria-label={unreadLabel}>{unread > 99 ? '99+' : unread}</span>}
            </NavLink>
          ))}
          {assistantEnabled && <button type="button" className="side-btn" onClick={openAssistant}><Icon name="star" />{t('Assistant')}</button>}
          {(!!drafts || pathname.startsWith('/a-valider')) && (
            <NavLink to="/a-valider"><Icon name="check" />{t('À valider')}
              {!!drafts && <span className="nav-badge" aria-label={t('{n} à valider', { n: drafts })}>{drafts > 99 ? '99+' : drafts}</span>}
            </NavLink>
          )}
          <div className="side-label">{t('Mon espace')}</div>
          {MANAGE.map(n => <NavLink key={n.to} to={n.to}><Icon name={n.icon} />{t(n.label)}
            {n.to === '/partage' && invitations > 0 && <span className="nav-badge" aria-label={invitations > 1 ? t('{n} invitations', { n: invitations }) : t('{n} invitation', { n: invitations })}>{invitations}</span>}
          </NavLink>)}
        </nav>
        <div className="side-foot small muted" style={{ padding: '12px 12px 0' }}>
          <div className="row-nw" style={{ gap: 8 }}>
            <span className="grow ellipsis" title={me?.email || ''}>{me?.email || t('Même compte que chapote.fr')}</span>
            <button type="button" className="btn btn-ghost icon-btn btn-sm" aria-label={t('Se déconnecter')} title={t('Se déconnecter')}
                    onClick={() => { if (window.confirm(t('Se déconnecter ?'))) signOut() }}><Icon name="logout" size={18} /></button>
          </div>
          <span className="tiny">{t('Même compte que chapote.fr')}</span>
        </div>
      </aside>

      <div style={{ minWidth: 0 }}>
        <header className="appbar">
          {composing
            ? <Link to="/planning" className="btn btn-ghost icon-btn only-mobile" aria-label={t('Retour au planning')}><Icon name="left" /></Link>
            : <span className="only-mobile row-nw" style={{ gap: 8, minWidth: 0 }}><Brand to="/planning" /></span>}
          <span className={`appbar-title${composing ? '' : ' only-desktop'}`}>{title}</span>
          <span className="grow" />
          {!composing && <HeaderActions drafts={drafts || 0} invitations={invitations} />}
        </header>
        {filtered && <ScopeBar />}
        <main id="contenu" className={`content${composing ? ' no-tabbar' : ''}`}>
          {!pathname.startsWith('/drive/') && <StorageGate />}
          <PageBoundary path={pathname}><Suspense fallback={fallback ?? null}><Outlet /></Suspense></PageBoundary>
        </main>
      </div>

      {!composing && (
        <nav className="tabbar" aria-label={t('Navigation principale')}>
          {NAV.slice(0, 2).map(n => <NavLink key={n.to} to={n.to} className={() => (isOn(pathname, n) ? 'active' : '')}><Icon name={n.icon} size={22} />{t(n.label)}</NavLink>)}
          {canEdit ? <Link to="/nouvelle" className="fab" aria-label={t('Nouvelle publication')}><Icon name="plus" size={26} /></Link> : <span />}
          <NavLink to="/commentaires" className={() => (pathname.startsWith('/commentaires') ? 'active' : '')}>
            <span className="tab-ic"><Icon name="comment" size={22} /><Count n={unread} label={unreadLabel} /></span>{t('Commentaires')}
          </NavLink>
          {assistantEnabled
            ? <button type="button" className="tab-btn" onClick={openAssistant}><Icon name="star" size={22} />{t('Assistant')}</button>
            : <NavLink to="/bibliotheque" className={() => (pathname.startsWith('/bibliotheque') ? 'active' : '')}><Icon name="folder" size={22} />{t('Bibliothèque')}</NavLink>}
        </nav>
      )}
    </div>
  )
}
