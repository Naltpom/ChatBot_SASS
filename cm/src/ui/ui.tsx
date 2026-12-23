import { createPortal } from 'react-dom'
import { PlatformLogo } from './PlatformLogo'
import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject, type SyntheticEvent } from 'react'
import { Link } from 'react-router-dom'
import { PLATFORM_LABEL, type GroupColor, type Platform, type TargetStatus } from '../lib/api'
import { STATUS, signed } from '../lib/format'
import { t } from '../lib/i18n'

/** Chapeau Chapote (même marque que chapote.fr). */
/** Logo Chapote CM : trois cartes de vidéos verticales empilées, la première avec le bouton lecture,
 *  blanc sur la couleur de l'app (orange par défaut). Même dessin que l'icône d'onglet (public/favicon.svg) et que l'app mobile. */
export function BrandMark({ size = 32 }: { size?: number }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" style={{ width: size, height: size }}>
      <rect width="24" height="24" rx="6.2" style={{ fill: 'var(--logo, #F05A28)' }} />
      <rect x="5" y="6.2" width="7.4" height="12.2" rx="1.8" fill="#fff" opacity=".45" />
      <rect x="8.3" y="5.4" width="7.4" height="12.2" rx="1.8" fill="#fff" opacity=".7" />
      <rect x="11.6" y="4.6" width="7.4" height="12.8" rx="1.8" fill="#fff" />
      <path d="M14.3 8.8v4.6l3.6-2.3z" style={{ fill: 'var(--logo, #F05A28)' }} />
    </svg>
  )
}

/** `to` : lien du routeur ; `href` : adresse complète, pour une page de l'autre zone (vitrine depuis l'app). */
export function Brand({ to, href }: { to?: string; href?: string }) {
  const inner = <><BrandMark size={28} /><span>Chapote CM</span></>
  if (href !== undefined) return <a href={href} className="brand" aria-label={t('Chapote CM, accueil')}>{inner}</a>
  return to !== undefined ? <Link to={to} className="brand" aria-label={t('Chapote CM, accueil')}>{inner}</Link> : <span className="brand">{inner}</span>
}

export function PlatformTag({ platform, label }: { platform: Platform; label?: string | null }) {
  return <span className="ptag"><PlatformLogo platform={platform} size={14} /><span>{label ?? PLATFORM_LABEL[platform]}</span></span>
}

export function GroupDot({ color }: { color: GroupColor | null | undefined }) {
  return <span aria-hidden="true" className={`gdot g-${color || 'slate'}`} />
}

export function StatusText({ status }: { status: TargetStatus }) {
  const s = STATUS[status]
  return <span className={`status status-${s.tone}`}>{t(s.label)}</span>
}

export function Delta({ value, suffix = '' }: { value: number | null | undefined; suffix?: string }) {
  if (value == null) return null
  return <span className={value > 0 ? 'delta-up' : value < 0 ? 'delta-down' : 'muted'}>{signed(value)}{suffix}</span>
}

export function Msg({ kind = 'info', children }: { kind?: 'err' | 'info' | 'ok'; children: ReactNode }) {
  return <div className={`msg msg-${kind}`} role={kind === 'err' ? 'alert' : 'status'}>{children}</div>
}

export function Loading({ label = t('Chargement…') }: { label?: string }) {
  return <p className="muted small" role="status">{label}</p>
}

/** Blocs gris animés pendant le chargement (évite les sauts de mise en page). */
export function Skeleton({ h = 80, n = 1, style }: { h?: number; n?: number; style?: React.CSSProperties }) {
  return <>{Array.from({ length: n }, (_, i) => <div key={i} className="skeleton" style={{ height: h, ...style }} aria-hidden="true" />)}</>
}

export function Empty({ title, icon = 'calendar', children }: { title: string; icon?: IconName; children?: ReactNode }) {
  return (
    <div className="card empty">
      <span className="empty-ico"><Icon name={icon} size={24} /></span>
      <h2>{title}</h2>
      {children && <div className="muted" style={{ maxWidth: 460 }}>{children}</div>}
    </div>
  )
}

export function Seg<T extends string | number>({ value, options, onChange, label }:
  { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, l]) => (
        <button key={String(v)} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>
      ))}
    </div>
  )
}

export function Avatar({ src, name, platform, size }: { src: string | null | undefined; name: string | null | undefined; platform?: Platform; size?: 'sm' }) {
  const cls = `avatar${size === 'sm' ? ' avatar-sm' : ''}`
  const img = src
    ? <img className={cls} src={src} alt="" referrerPolicy="no-referrer" loading="lazy" />
    : <span className={cls} aria-hidden="true">{(name || '?').replace('@', '').slice(0, 1).toUpperCase()}</span>
  if (!platform) return img
  return <span className="avatar-wrap">{img}<span className="pbadge"><PlatformLogo platform={platform} size={size === 'sm' ? 12 : 16} /></span></span>
}

// React 18 rend l'attribut `closedby` tel quel, mais ses types ne le connaissent pas.
declare module 'react' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- la fusion avec l'interface de React impose son paramètre
  interface DialogHTMLAttributes<T> { closedby?: 'any' | 'closerequest' | 'none' }
}

/** Feuille qui monte du bas sur mobile, fenêtre centrée sur ordinateur : `dialog` modal, Échap (natif) et clic à côté
 *  ferment. `role="alertdialog"` (demande de confirmation, ui/confirm.tsx) : focus sur `initialFocus` ; sans
 *  `title`, ni titre ni croix (`labelledBy` désigne alors un texte du contenu). Une feuille reste ouverte tant que le
 *  parent la rend. `locked` (envoi en cours) : ni Échap ni clic à côté ne la ferment ; une tentative de fermeture
 *  vue (clic à côté, croix, `cancel` des navigateurs sans `closedby`) affiche pourquoi dans la feuille. */
export function Sheet({ title, onClose, children, labelledBy = 'sheet-title', describedBy, role = 'dialog', initialFocus, className, locked = false }: {
  title?: ReactNode; onClose: () => void; children: ReactNode; labelledBy?: string; describedBy?: string
  role?: 'dialog' | 'alertdialog'; initialFocus?: RefObject<HTMLElement>; className?: string; locked?: boolean
}) {
  const dlg = useRef<HTMLDialogElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  const mounted = useRef(false)
  const focusBack = useRef<Element | null>(null)
  useLayoutEffect(() => { close.current = onClose })
  const [refused, setRefused] = useState(false)
  if (refused && !locked) setRefused(false)
  const refuse = () => setRefused(true)
  // Une seule fois à l'ouverture (onClose change à chaque rendu du parent : ne pas reprendre le focus).
  useLayoutEffect(() => {
    const d = dlg.current
    mounted.current = true
    if (d && !d.open) d.showModal()
    ;(initialFocus?.current || box.current)?.focus()
    return () => {
      mounted.current = false
      // close() rend le focus à l'élément d'origine ; retirée du document encore ouverte, la fenêtre ne le rendrait pas.
      d?.close()
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- initialFocus n'est lu qu'à l'ouverture
  // Repli des navigateurs sans `closedby` : Échap envoie `cancel`, refusé pour une feuille gardée ; un 2ᵉ `cancel` sans
  // geste entre les deux n'est pas annulable et ferme la fenêtre, rouverte tant que le parent la rend.
  const reopen = () => {
    const d = dlg.current
    if (!mounted.current || !d?.isConnected || d.open) return
    d.showModal()
    const focused = focusBack.current
    ;(focused instanceof HTMLElement && d.contains(focused) ? focused : box.current)?.focus()
  }
  // `cancel` et `close` d'une fenêtre ouverte par-dessus remontent l'arbre React jusqu'ici : seuls les siens comptent.
  const onCancel = (e: SyntheticEvent<HTMLDialogElement>) => {
    if (e.target !== e.currentTarget || !locked) return
    e.preventDefault()
    focusBack.current = document.activeElement
    refuse()
  }
  // Un `close` arrive après coup : la fenêtre a pu être rouverte entre-temps (effet rejoué par React en développement).
  const onDialogClose = (e: SyntheticEvent<HTMLDialogElement>) => {
    if (e.target !== e.currentTarget || !mounted.current || e.currentTarget.open) return
    if (locked) refuse(); else close.current()
    requestAnimationFrame(reopen)
  }
  const head = role !== 'alertdialog' || title !== undefined
  // Rendue dans <body> : la bulle de l'assistant se cache sur `body > .sheet-back` (styles.css).
  return createPortal(
    <dialog ref={dlg} className="sheet-back" role={role === 'alertdialog' ? 'alertdialog' : undefined}
            aria-labelledby={labelledBy} aria-describedby={describedBy} closedby={locked ? 'none' : undefined}
            onCancel={onCancel} onClose={onDialogClose} onClick={locked ? refuse : onClose}>
      <div className={className ? `sheet ${className}` : 'sheet'} ref={box} tabIndex={-1} onClick={e => e.stopPropagation()}>
        {head && (
          <div className="sheet-head">
            <h1 id={labelledBy} className="sheet-title">{title}</h1>
            <button type="button" className="btn btn-ghost icon-btn btn-sm" aria-label={t('Fermer')} onClick={locked ? refuse : onClose}><Icon name="close" /></button>
          </div>
        )}
        {children}
        {/* Zone annoncée présente dès que la feuille est gardée : un texte ajouté ensuite est lu par les lecteurs d'écran. */}
        {locked && <p role="status" className="small muted">{refused ? t('Opération en cours : attendez qu’elle se termine pour fermer cette fenêtre.') : ''}</p>}
      </div>
    </dialog>,
    document.body,
  )
}

export type IconName = 'left' | 'right' | 'down' | 'up' | 'upload' | 'refresh' | 'external' | 'home' | 'calendar' | 'chart'
  | 'users' | 'plus' | 'close' | 'video' | 'eye' | 'eye-off' | 'heart' | 'comment' | 'share' | 'bookmark' | 'check'
  | 'layers' | 'clock' | 'logout' | 'grid' | 'list' | 'trend' | 'edit' | 'trash' | 'bolt' | 'shield' | 'link' | 'menu' | 'search' | 'star' | 'settings' | 'folder' | 'info' | 'download' | 'bell'
  | 'image' | 'text' | 'tag' | 'mic' | 'play' | 'pause' | 'copy' | 'warning'

const PATHS: Record<IconName, string> = {
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z',
  play: 'M7 4.5v15l12-7.5z',
  pause: 'M8 5v14M16 5v14',
  copy: 'M9 9h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1V10a1 1 0 0 1 1-1zM5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1',
  warning: 'M12 3.5L2.5 20h19zM12 10v4.5M12 17.2v.1',
  folder: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
  star: 'M12 3.5l2.6 5.3 5.9.9-4.25 4.1 1 5.8L12 16.9 6.75 19.6l1-5.8L3.5 9.7l5.9-.9z',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5v.5',
  download: 'M12 4v12M7 11l5 5 5-5M4 20h16',
  left: 'M15 18l-6-6 6-6',
  right: 'M9 18l6-6-6-6',
  down: 'M6 9l6 6 6-6',
  up: 'M6 15l6-6 6 6',
  upload: 'M12 16V4M7 9l5-5 5 5M4 20h16',
  refresh: 'M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7',
  external: 'M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5',
  home: 'M4 10.5L12 4l8 6.5V20a1 1 0 0 1-1 1h-5v-6h-4v6H5a1 1 0 0 1-1-1z',
  calendar: 'M7 3v3M17 3v3M4 9h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  users: 'M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM20 20v-1.5a3.5 3.5 0 0 0-2.5-3.35M15.5 4.15a3.5 3.5 0 0 1 0 6.7',
  plus: 'M12 5v14M5 12h14',
  close: 'M6 6l12 12M18 6L6 18',
  video: 'M4 6h11a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1zM16 10l5-3v10l-5-3',
  eye: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  'eye-off': 'M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6A17 17 0 0 0 2 12s3.5 7 10 7a9.7 9.7 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2',
  heart: 'M12 20s-7-4.4-9-9a4.8 4.8 0 0 1 9-3 4.8 4.8 0 0 1 9 3c-2 4.6-9 9-9 9z',
  comment: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z',
  share: 'M17 2l4 4-4 4M3 12v-1a5 5 0 0 1 5-5h13M7 22l-4-4 4-4M21 12v1a5 5 0 0 1-5 5H3',
  bookmark: 'M6 3h12v18l-6-4-6 4z',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  layers: 'M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5',
  clock: 'M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z',
  logout: 'M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 17l-5-5 5-5M5 12h11',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  list: 'M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01',
  trend: 'M3 17l6-6 4 4 8-8M15 7h6v6',
  edit: 'M4 20h4L19 9l-4-4L4 16zM14 6l4 4',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  bolt: 'M13 2L4 14h7l-1 8 9-12h-7z',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  menu: 'M4 7h16M4 12h16M4 17h16',
  image: 'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM4 16l5-5 4 4 3-3 4 4M15 8.5h.01',
  text: 'M5 6h14M5 10h14M5 14h14M5 18h9',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3M8.5 21h7',
  tag: 'M20.6 13.4l-7.2 7.2a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8zM7.5 7.5h.01',
  bell: 'M6 9a6 6 0 1 1 12 0c0 6 2.5 8 2.5 8h-17S6 15 6 9zM10 20.5a2.2 2.2 0 0 0 4 0',
}

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" style={{ flex: 'none' }}><path d={PATHS[name]} /></svg>
  )
}
