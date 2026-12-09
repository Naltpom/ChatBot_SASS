// Coque de l'application, alignée sur l'app mobile (docs/CM.md).
// Ordinateur : barre latérale avec le menu de l'app ouverte (home-nav.ts), puis « Gérer » : Mes réseaux · Partage ·
// Bibliothèque (si Content est disponible) ; en haut, le titre de la page, la cloche et l'avatar (Réglages, Aide et
// avis, Se déconnecter…). Téléphone : la barre du bas de l'app ouverte ; en haut le titre, la cloche et l'avatar, qui
// ouvre la feuille « Moi » (Mes réseaux, Partage, Bibliothèque, Réglages…).
// Pages de suivi (Planning, Stats, Vidéos, Commentaires, Brouillons) : barre de filtres (Tous, groupes, comptes) ;
// sur téléphone, une puce « Afficher : … ».
// L'assistant n'est pas dans la navigation : c'est la bulle en bas à droite (ChapoteAssistant, monté dans main.tsx).
// À partir de 2 apps, le lanceur des apps (Launcher.tsx) remplace le logo. App ouverte : celle de l'adresse ; une page
// partagée (Bibliothèque, Réglages…) garde l'app ouverte juste avant, sinon la dernière app choisie au lanceur.
import { StorageGate } from './Storage'
import { driveVisible } from '../core/storage.ts'
import { Component, Suspense, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useSession } from '../session'
import { getDraftCount, getProposalCount, getUnread, PLATFORM_LABEL, UNREAD_EVENT, type Account, type Group } from '../api'
import { PlatformLogo } from './PlatformLogo'
import { useChanged, useDesktop } from '../hooks'
import { AccountPicker, accKey, usePins, type PinKey } from './AccountPicker'
import { NotificationBell } from './NotificationBell'
import { Avatar, Brand, Icon, Sheet, type IconName } from './ui'
import { usePopover } from './popover'
import { ADMIN_ENABLED, WHATS_NEW_ENABLED } from '../features'
import { avatarBadge, backLabel, backTo, badgeKeys, desktopAvatarBadge, driveMatters, pageTitle, type Waiting } from '../nav'
import { TooYoungScreen } from './TooYoung'
import LegalBanner from './LegalBanner'
import { useNewsUnseen } from '../news'
import { takeWelcomeReturn } from '../onboarding'
import { t } from '../i18n'
import { AppVersion } from './AppVersion'
import { GroupAvatar } from './GroupAvatar'
import { Launcher, useAppsPrefs, useLauncherUpkeep } from './Launcher'
import { useFlagsOn } from './Flags'
import { APPS, homeApp, launcherCurrentApp, launcherHas, showLauncher, type AppId } from '../core/apps.ts'
import { mainNav, manageNav, type MainItem } from '../home-nav'

type NavItem = { to: string; label: string; icon: IconName; wait?: keyof Waiting; hint?: string }
const MANAGE: NavItem[] = [
  { to: '/comptes', label: 'Mes réseaux', icon: 'users', wait: 'reconnect' },
  { to: '/partage', label: 'Partage', icon: 'share', wait: 'invitations' },
  { to: '/bibliotheque', label: 'Bibliothèque', icon: 'folder' },
]
const WHATS_NEW: NavItem[] = WHATS_NEW_ENABLED ? [{ to: '/quoi-de-neuf', label: 'Quoi de neuf', icon: 'star', wait: 'news' }] : []
const ADMIN: NavItem[] = ADMIN_ENABLED ? [{ to: '/admin', label: 'Administration', icon: 'shield' }] : []
/** Menu de l'avatar sur ordinateur (la barre latérale a déjà le reste) ; « Se déconnecter » en dessous. */
const ME_MENU = (superadmin: boolean): NavItem[] => [
  { to: '/reglages', label: 'Réglages', icon: 'settings' }, ...WHATS_NEW,
  { to: '/reglages/aide', label: 'Aide et avis', icon: 'info' }, ...(superadmin ? ADMIN : []),
]
/** Feuille « Moi » sur téléphone : ce qui n'est pas dans la barre du bas, comme « Gérer » (`manageNav`). Mêmes
 *  libellés que l'app. */
const ME_SHEET = (superadmin: boolean, library: boolean): NavItem[] => [
  ...manageNav(MANAGE, library),
  { to: '/reglages', label: 'Réglages', icon: 'settings' }, ...WHATS_NEW,
  { to: '/reglages/aide', label: 'Aide et avis', icon: 'info' }, ...(superadmin ? ADMIN : []),
]
const FILTERED = (path: string) => ['/planning', '/brouillons', '/stats', '/videos', '/commentaires'].some(p => path.startsWith(p))
/** Ce qui attend, en clair (sous-titres de la feuille « Moi » et lecteurs d'écran). */
const waitLabel = (k: keyof Waiting, n: number) => k === 'invitations' ? (n > 1 ? t('{n} invitations', { n }) : t('{n} invitation', { n }))
  : k === 'reconnect' ? (n > 1 ? t('{n} comptes à reconnecter', { n }) : t('{n} compte à reconnecter', { n }))
  : k === 'news' ? (n > 1 ? t('{n} nouveautés', { n }) : t('{n} nouveauté', { n }))
  : n > 1 ? t('{n} brouillons', { n }) : t('{n} brouillon', { n })
const badgeText = (n: number) => (n > 99 ? '99+' : String(n))

/** Barre de filtres des pages de suivi (ordinateur) : « Tous » (mes comptes + les groupes partagés avec moi), vos
 *  épinglés, vos derniers choix, et « Choisir… » (recherche, onglets Groupes / Comptes). Les groupes
 *  se cumulent (plusieurs à la fois) ; un compte s'affiche seul. Toujours une seule ligne. Téléphone : une puce
 *  « Afficher : … » qui ouvre le même choix (comme l'app). */
function ScopeBar() {
  const { groups, picked, toggleGroup, setGroup, accounts, account, setAccount, ownerOf } = useSession()
  const desktop = useDesktop()
  const { pins, recent, togglePin, touch } = usePins('all')
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const more = useRef<HTMLButtonElement>(null)
  // Sous la barre : écart de 5 px, plus sa bordure basse de 1 px.
  const panel = useRef<HTMLDivElement>(null)
  const popover = usePopover(panel, open && desktop, {
    trigger: more, anchor: box, inline: true, place: { align: 'start', gap: 5, offset: 32 }, initialFocus: 'input',
    onClose: () => setOpen(false),
  })
  if (accounts.length < 2 && !groups.length) return null

  const isOn = (k: PinKey) => (k.startsWith('a:') ? account === k.slice(2) : !account && picked.includes(Number(k.slice(2))))
  const all = !account && !picked.length
  type Item = { k: PinKey; g: Group; a?: undefined } | { k: PinKey; a: Account; g?: undefined }
  const resolve = (k: PinKey): Item | null => {
    if (k.startsWith('g:')) { const g = groups.find(x => x.id === Number(k.slice(2))); return g ? { k, g } : null }
    const a = accounts.find(x => accKey(x) === k.slice(2)); return a ? { k, a } : null
  }
  const current: PinKey[] = account ? [`a:${account}`] : picked.map(id => `g:${id}` as PinKey)
  const shown: Item[] = []
  for (const k of [...pins, ...recent.filter(r => !pins.includes(r)).slice(0, 3), ...current]) {
    const r = shown.some(s => s.k === k) ? null : resolve(k)
    if (r) shown.push(r)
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
  // Téléphone : une seule puce « Afficher : … ▾ » sous le titre, comme l'app ; elle ouvre le même choix.
  if (!desktop) {
    const oneAcc = account ? accounts.find(x => accKey(x) === account) : undefined
    const oneGroup = !account && picked.length === 1 ? groups.find(g => g.id === picked[0]) : undefined
    const sel = oneAcc ? (oneAcc.name || PLATFORM_LABEL[oneAcc.platform]) : oneGroup ? oneGroup.name
      : picked.length > 1 ? t('{n} groupes', { n: picked.length }) : t('Tous')
    return (
      <div className="scopebar scopebar-one">
        <div className="scopebar-in">
          <button type="button" className="fchip" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}
                  aria-label={t('Afficher : {label}. Changer', { label: sel })}>
            {oneGroup && <GroupAvatar group={oneGroup} />}
            {t('Afficher : {label}', { label: sel })}<Icon name="down" size={14} />
          </button>
        </div>
        {open && <Sheet title={t('Groupes et comptes affichés')} onClose={() => setOpen(false)}>{picker}</Sheet>}
      </div>
    )
  }
  return (
    <div className="scopebar" ref={box}>
      <div className="scopebar-in" role="toolbar" aria-label={t('Filtrer par groupe ou compte')}
           onWheel={e => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) e.currentTarget.scrollLeft += e.deltaY }}>
        <button type="button" className="fchip" aria-pressed={all} onClick={() => pick({ group: null, account: null })}
                title={t('Mes comptes et les groupes partagés avec moi')}>
          {t('Tous')} <span className="fchip-n">{accounts.length}</span>
        </button>
        {shown.map(r => {
          const k = r.k
          const on = isOn(k)
          const owner = ownerOf(r.g ? r.g : r.a)
          return r.g ? (
            <button key={k} type="button" className="fchip" aria-pressed={on} onClick={() => pick({ group: r.g.id, account: null })}
                    title={`${r.g.accounts.length > 1 ? t('Groupe · {n} comptes', { n: r.g.accounts.length }) : t('Groupe · {n} compte', { n: r.g.accounts.length })}${owner ? t(' · partagé par {owner}', { owner }) : ''}`}>
              <GroupAvatar group={r.g} />{r.g.name}{pins.includes(k) && <span className="sr-only"> {t('(épinglé)')}</span>}
            </button>
          ) : (
            <button key={k} type="button" className="fchip fchip-acc" aria-pressed={on} onClick={() => pick({ group: null, account: accKey(r.a) })}
                    title={`${PLATFORM_LABEL[r.a.platform]}${owner ? t(' · de {owner}', { owner }) : ''}`}>
              <span className="fchip-av"><Avatar src={r.a.avatar_url} name={r.a.name} size="sm" /><PlatformLogo platform={r.a.platform} size={12} /></span>
              {r.a.name || PLATFORM_LABEL[r.a.platform]}
            </button>
          )
        })}
        <button ref={more} type="button" className="fchip fchip-more" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(o => !o)}>
          <Icon name="search" size={16} />{label || t('Choisir…')}
        </button>
      </div>
      {open && desktop && <div ref={panel} popover={popover} className="scope-pop" role="dialog" aria-label={t('Choisir les groupes ou le compte affichés')}>{picker}</div>}
      {open && !desktop && <Sheet title={t('Groupes et comptes affichés')} onClose={() => setOpen(false)}>{picker}</Sheet>}
    </div>
  )
}

/** Liens du menu de l'avatar ; ce qui attend s'affiche en sous-titre, avec un point. */
function MeList({ items, waiting, onPick }: { items: NavItem[]; waiting: Waiting; onPick: () => void }) {
  return (
    <nav className="gearmenu" aria-label={t('Moi')}>
      {items.map(it => {
        const n = it.wait ? waiting[it.wait] : 0
        return (
          <Link key={it.to} to={it.to} className="gearmenu-item" onClick={onPick}>
            <span className="gearmenu-ic"><Icon name={it.icon} size={18} /></span>
            <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
              <span className="strong">{t(it.label)}</span>
              {it.wait && n > 0 ? <span className="tiny muted ellipsis">{waitLabel(it.wait, n)}</span>
                : it.hint && <span className="tiny muted ellipsis">{t(it.hint)}</span>}
            </span>
            {n > 0 && <span className="me-dot" aria-hidden="true" />}
          </Link>
        )
      })}
    </nav>
  )
}

/** En haut à droite : la cloche, puis l'avatar (menu sur ordinateur, feuille « Moi » sur téléphone). La pastille
 *  de l'avatar dit ce qui attend ; sur ordinateur, seulement les nouveautés (le reste est dans la barre latérale,
 *  « Quoi de neuf » n'est que dans ce menu). */
function HeaderActions({ waiting, library }: { waiting: Waiting; library: boolean }) {
  const desktop = useDesktop()
  const { me, signOut } = useSession()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLSpanElement>(null)
  const { pathname } = useLocation()
  const pageChanged = useChanged(pathname)
  if (pageChanged) setOpen(false)
  useEffect(() => {
    if (!open || !desktop) return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open, desktop])
  const superadmin = !!me?.is_superadmin
  const badge = desktop ? desktopAvatarBadge(waiting) : avatarBadge(waiting)
  const what = badgeKeys().filter(k => waiting[k] > 0).map(k => waitLabel(k, waiting[k])).join(', ')
  // Se déconnecter : tout de suite, sans question (rien n'est perdu ; c'est l'usage). « De partout » est seulement dans
  // Réglages → Mon compte.
  const logout = () => { setOpen(false); signOut() }
  return (
    <span className="row-nw" style={{ gap: 2, position: 'relative' }} ref={box}>
      <NotificationBell />
      <button type="button" className="btn btn-ghost me-btn" aria-haspopup={desktop ? 'menu' : 'dialog'} aria-expanded={open}
              aria-label={badge && what ? t('Moi ({what})', { what }) : t('Moi')} title={me?.email || undefined} onClick={() => setOpen(o => !o)}>
        <Avatar src={me?.avatar_url} name={me?.name || me?.email} size="sm" />
        {desktop && <Icon name="down" size={14} />}
        {badge?.kind === 'count' && <span className="nav-badge me-badge" aria-hidden="true">{badgeText(badge.n)}</span>}
        {badge?.kind === 'dot' && <span className="me-dot me-badge" aria-hidden="true" />}
      </button>
      {open && desktop && (
        <div className="menu-pop gearmenu-pop">
          <div className="me-head">
            <Avatar src={me?.avatar_url} name={me?.name || me?.email} />
            <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
              <span className="strong ellipsis">{me?.name}</span>
              <span className="tiny muted ellipsis">{me?.email}</span>
            </span>
          </div>
          <MeList items={ME_MENU(superadmin)} waiting={waiting} onPick={() => setOpen(false)} />
          <button type="button" className="gearmenu-item me-logout" onClick={logout}>
            <span className="gearmenu-ic"><Icon name="logout" size={18} /></span><span className="strong">{t('Se déconnecter')}</span>
          </button>
        </div>
      )}
      {open && !desktop && <Sheet title={t('Moi')} onClose={() => setOpen(false)}><MeList items={ME_SHEET(superadmin, library)} waiting={waiting} onPick={() => setOpen(false)} /></Sheet>}
    </span>
  )
}

/** Commentaires à traiter + messages privés non lus de Community : pastille de la Boîte, point et nombre du
 *  lanceur (relu toutes les 60 s, au retour sur l'onglet, à chaque notification reçue et après une action sur un
 *  commentaire : UNREAD_EVENT). */
function useUnread(pathname: string) {
  const [n, setN] = useState(0)
  useEffect(() => {
    let alive = true
    const load = () => { if (!document.hidden) getUnread().then(r => { if (alive) setN(r.total) }).catch(() => {}) }
    load()
    const timer = window.setInterval(load, 60000)
    const onMsg = (e: MessageEvent) => { if (e.data?.type === 'cm-notification') load() }
    document.addEventListener('visibilitychange', load)
    window.addEventListener(UNREAD_EVENT, load)
    navigator.serviceWorker?.addEventListener?.('message', onMsg)
    return () => { alive = false; window.clearInterval(timer); document.removeEventListener('visibilitychange', load); window.removeEventListener(UNREAD_EVENT, load); navigator.serviceWorker?.removeEventListener?.('message', onMsg) }
  }, [pathname])
  return n
}

const Count = ({ n, label }: { n: number; label: string }) =>
  n > 0 ? <span className="tab-count" aria-label={label}>{badgeText(n)}</span> : null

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

/** Lecture indispensable en échec (réseau, serveur en panne) : message et « Réessayer », sans déconnecter. */
export function LoadError({ onRetry }: { onRetry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const retry = () => { setBusy(true); onRetry().finally(() => setBusy(false)) }
  return (
    <div className="card col" role="alert" style={{ gap: 10, alignItems: 'flex-start' }}>
      <h2 style={{ margin: 0 }}>{t('Chargement impossible')}</h2>
      <p className="small muted" style={{ margin: 0 }}>{t('Chapote CM ne répond pas pour le moment. Vérifiez votre connexion puis réessayez.')}</p>
      <button type="button" className="btn btn-primary" disabled={busy} aria-busy={busy} onClick={retry}>{t('Réessayer')}</button>
    </div>
  )
}

export default function Layout({ fallback }: { fallback?: ReactNode }) {
  const { pathname, search } = useLocation()
  const { invitations, accounts, scope, me, identity, signOut, config, configError, refresh, spaces } = useSession()
  const apps = config?.apps
  const launcher = showLauncher(apps)
  const home = APPS[homeApp(apps)].siteHome
  // Bibliothèque (dossiers Google Drive) : avec Content, et seulement si un de mes tiroirs a déjà relié un Drive.
  const library = launcherHas(apps, 'content') && spaces.some(sp => driveVisible(sp.storage))
  // App ouverte gardée pour les pages partagées ; notée seulement une fois les préférences lues, pour qu'une page
  // partagée ouverte directement prenne la dernière app choisie au lanceur.
  const { prefs, failed } = useAppsPrefs()
  const [opened, setOpened] = useState<AppId | null>(null)
  const app = launcherCurrentApp(pathname, apps, 'site', opened ?? prefs?.last)
  if ((prefs || failed || !launcher) && opened !== app) setOpened(app)
  const nav = mainNav(app, useFlagsOn(), !!me?.is_superadmin)
  useLauncherUpkeep()
  const composing = pathname === '/nouvelle'
  const filtered = FILTERED(pathname)
  // Sans être superadmin, l'administration se présente comme une adresse inconnue (ni titre ni retour).
  const superadmin = !!me?.is_superadmin
  const rawTitle = pageTitle(pathname, superadmin)
  const title = rawTitle ? t(rawTitle) : null
  const back = backTo(pathname, superadmin)
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  // Retour d'une connexion de compte lancée depuis /bienvenue : on reprend l'étape où l'on était.
  const goTo = useNavigate()
  useEffect(() => { if (pathname === '/comptes' && takeWelcomeReturn()) goTo('/bienvenue', { replace: true }) }, [pathname]) // eslint-disable-line react-hooks/exhaustive-deps -- seul un changement de page décide du retour à /bienvenue ; goTo est lu à ce moment
  // Vidéos à valider (pastille) : relu à chaque changement de page. Le lien reste toujours visible (la page
  // explique ce qui y arrive quand elle est vide).
  const [drafts, setDrafts] = useState(0)
  useEffect(() => {
    Promise.all([getProposalCount(scope).then(r => r.open).catch(() => 0), getDraftCount(scope).then(r => r.n).catch(() => 0)])
      .then(([a, b]) => setDrafts(a + b))
  }, [scope, pathname])
  // Comptes à reconnecter : seulement les miens (reconnecter est le geste du propriétaire).
  const reconnect = accounts.filter(a => a.needs_reconnect && a.mine !== false).length
  const news = useNewsUnseen()
  const waiting: Waiting = { invitations, reconnect, drafts, news }
  const unread = useUnread(pathname)
  const unreadLabel = unread > 1 ? t('{n} commentaires ou messages non lus', { n: unread }) : t('{n} commentaire ou message non lu', { n: unread })

  const tab = (n: MainItem) => {
    const on = n.on(pathname, search)
    return (
      <Link key={n.to} to={n.to} className={on ? 'active' : ''} aria-current={on ? 'page' : undefined}>
        {n.unread ? <span className="tab-ic"><Icon name={n.icon} size={22} /><Count n={unread} label={unreadLabel} /></span>
          : n.drafts ? <span className="tab-ic"><Icon name={n.icon} size={22} /><Count n={drafts} label={waitLabel('drafts', drafts)} /></span>
          : <Icon name={n.icon} size={22} />}
        {t(n.label)}
      </Link>
    )
  }

  // Étape d'identité (même règle que l'app) : sous l'âge minimum, le site reste fermé jusqu'à l'anniversaire ;
  // étape pas faite (nom, date de naissance, conditions), retour à /bienvenue. /compte reste ouvert.
  if (identity?.blocked_until) return <TooYoungScreen id={identity} onSignOut={signOut} />
  if (identity && !identity.done && !pathname.startsWith('/compte')) return <Navigate to="/bienvenue" replace />

  return (
    <div className="app">
      <a href="#contenu" className="skip">{t('Aller au contenu')}</a>
      <aside className="sidebar" aria-label={t('Navigation')}>
        {launcher ? <Launcher variant="side" current={app} unread={unread} /> : <Brand to={home} />}
        {nav.fab && <Link to="/nouvelle" className="btn btn-primary btn-block" style={{ margin: '8px 0 10px' }}><Icon name="plus" />{t('Nouvelle publication')}</Link>}
        <nav className="side-nav" aria-label={t('Navigation principale')}>
          {nav.side.map(n => {
            const on = n.on(pathname, search)
            return (
              <Link key={n.to} to={n.to} className={on ? 'active' : ''} aria-current={on ? 'page' : undefined}><Icon name={n.icon} />{t(n.label)}
                {n.unread && unread > 0 && <span className="nav-badge" aria-label={unreadLabel}>{badgeText(unread)}</span>}
                {n.drafts && drafts > 0 && <span className="nav-badge" aria-label={waitLabel('drafts', drafts)}>{badgeText(drafts)}</span>}
              </Link>
            )
          })}
          <div className="side-label">{t('Gérer')}</div>
          {manageNav(MANAGE, library).map(n => {
            const w = n.wait ? waiting[n.wait] : 0
            return (
              <NavLink key={n.to} to={n.to}><Icon name={n.icon} />{t(n.label)}
                {n.wait === 'invitations' && w > 0 && <span className="nav-badge" aria-label={waitLabel(n.wait, w)}>{badgeText(w)}</span>}
                {n.wait === 'reconnect' && w > 0 && <span className="me-dot side-dot" role="img" aria-label={waitLabel(n.wait, w)} />}
              </NavLink>
            )
          })}
        </nav>
        <AppVersion />
      </aside>

      <div style={{ minWidth: 0 }}>
        <header className="appbar">
          {back
            ? <Link to={back} className="btn btn-ghost icon-btn only-mobile" aria-label={t(backLabel(back))}><Icon name="left" /></Link>
            : <span className="only-mobile row-nw" style={{ flex: 'none' }}>{launcher ? <Launcher variant="header" current={app} unread={unread} /> : <Brand to={home} />}</span>}
          {title && <span className="appbar-title ellipsis">{title}</span>}
          <span className="grow" />
          {!composing && <HeaderActions waiting={waiting} library={library} />}
        </header>
        {filtered && <ScopeBar />}
        <main id="contenu" className={`content${composing ? ' no-tabbar' : ''}`}>
          <LegalBanner />
          {/* Bandeau stockage presque plein ou plein : seulement là où le stockage compte (nav.ts). */}
          {driveMatters(pathname) && <StorageGate />}
          {configError
            ? <LoadError onRetry={refresh} />
            : <PageBoundary path={pathname}><Suspense fallback={fallback ?? null}><Outlet /></Suspense></PageBoundary>}
        </main>
      </div>

      {!composing && (
        <nav className="tabbar" aria-label={t('Navigation principale')}
             style={{ gridTemplateColumns: `repeat(${nav.left.length + nav.right.length + (nav.fab ? 1 : 0)}, 1fr)` }}>
          {nav.left.map(tab)}
          {/* Avec Content, toujours là comme sur ordinateur : /nouvelle explique quoi faire sans compte ou en « Lecture seule ». */}
          {nav.fab && <Link to="/nouvelle" className="fab" aria-label={t('Nouvelle publication')}><Icon name="plus" size={26} /></Link>}
          {nav.right.map(tab)}
        </nav>
      )}
    </div>
  )
}
