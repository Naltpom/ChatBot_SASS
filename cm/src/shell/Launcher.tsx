// Lanceur des apps (Content, Community, Clip, Chain) : affiché seulement à partir de 2 apps (core/socle/apps.ts).
// Ordinateur : l'app ouverte en haut de la barre latérale, qui ouvre le menu des apps. Téléphone : la pastille de l'app
// ouverte dans l'en-tête, avec une flèche, qui ouvre la feuille « Tes apps ».
// Commentaires non lus : un point sur la pastille hors de Community (sa Boîte a déjà la pastille), et leur nombre sur
// la ligne de Community.
// Préférences d'ouverture (GET/PATCH /api/cm/profile/apps) : lues seulement quand le lanceur existe, pour qu'un compte
// avec une seule app ne fasse aucune requête de plus.
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { getAppsPrefs, patchAppsPrefs } from '../lib/api'
import {
  APPS, homeCount, launcherApps, launcherHas, launcherPrunedSeen, launcherRecheckSeen, showLauncher,
  type AppId, type AppsPrefs,
} from '../core/socle/apps.ts'
import { useSession } from '../lib/session'
import { useChanged } from '../lib/hooks'
import { t } from '../lib/i18n'
import { Icon, Sheet } from '../ui/ui'

type PrefsState = { user: number; prefs: AppsPrefs | null; failed: boolean }
let state: PrefsState | null = null
/** Personne dont la lecture est en cours ; remis à null par un enregistrement, pour ignorer une lecture plus ancienne. */
let loading: number | null = null
const listeners = new Set<() => void>()
const emit = (next: PrefsState) => { state = next; listeners.forEach(l => l()) }
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }
const snapshot = () => state

function loadPrefs(user: number) {
  if (state?.user === user || loading === user) return
  loading = user
  getAppsPrefs()
    .then(prefs => { if (loading === user) emit({ user, prefs, failed: false }) })
    .catch(() => { if (loading === user) emit({ user, prefs: null, failed: true }) })
    .finally(() => { if (loading === user) loading = null })
}

async function savePrefs(user: number | null, patch: Partial<AppsPrefs>) {
  if (user == null) return
  if (loading === user) loading = null
  const cur = state?.user === user ? state.prefs : null
  if (cur) emit({ user, prefs: { ...cur, ...patch }, failed: false })
  try {
    emit({ user, prefs: await patchAppsPrefs(patch), failed: false })
  } catch (e) {
    if (cur) emit({ user, prefs: cur, failed: false })
    throw e
  }
}

/** Préférences d'ouverture de la personne connectée : null tant qu'elles ne sont pas lues, et toujours null sans
 *  lanceur. `failed` : lecture impossible, l'ouverture retombe sur la maison. */
export function useAppsPrefs() {
  const { me, config } = useSession()
  const user = me?.id ?? null
  const on = user != null && showLauncher(config?.apps)
  const snap = useSyncExternalStore(subscribe, snapshot)
  useEffect(() => { if (on && user != null) loadPrefs(user) }, [on, user])
  const mine = on && snap?.user === user ? snap : null
  return { prefs: mine?.prefs ?? null, failed: !!mine?.failed, save: (patch: Partial<AppsPrefs>) => savePrefs(user, patch) }
}

const COUNT_KEY = 'cm.apps.count'
function readCount(user: number): number | null {
  try {
    const v = JSON.parse(localStorage.getItem(COUNT_KEY) || 'null')
    return v && v.user === user && typeof v.n === 'number' ? v.n : null
  } catch { return null }
}
function writeCount(user: number, n: number) {
  try { localStorage.setItem(COUNT_KEY, JSON.stringify({ user, n })) } catch { /* stockage indisponible */ }
}

/** Retire de `seen` une app qui n'est plus disponible : rendue plus tard, elle revient en « Nouveau » au portail.
 *  Sans lanceur, les préférences ne sont relues qu'une fois, si cet appareil l'affichait à la session précédente. */
export function useLauncherUpkeep() {
  const { me, config } = useSession()
  const apps = config?.apps
  const user = me?.id ?? null
  const { prefs, save } = useAppsPrefs()
  const tried = useRef('')
  useEffect(() => {
    if (user == null || !config) return
    const previous = readCount(user)
    writeCount(user, homeCount(apps))
    if (!launcherRecheckSeen(previous, apps)) return
    getAppsPrefs()
      .then(p => { const seen = launcherPrunedSeen(p, apps); if (seen) return patchAppsPrefs({ seen }) })
      .catch(() => {})
  }, [user, config]) // eslint-disable-line react-hooks/exhaustive-deps -- apps dérive de config, déjà dans le tableau
  useEffect(() => {
    const seen = prefs && launcherPrunedSeen(prefs, apps)
    // Une seule tentative par valeur : un échec remet l'ancienne valeur et relancerait l'effet sans fin.
    if (!seen || tried.current === seen.join()) return
    tried.current = seen.join()
    save({ seen }).catch(() => {})
  }, [prefs, apps]) // eslint-disable-line react-hooks/exhaustive-deps -- save est une fonction neuve à chaque rendu : seuls prefs et apps relancent
}

/** Pastille d'une app : sa couleur et son icône. */
export function AppMark({ id, size = 34 }: { id: AppId; size?: number }) {
  return (
    <span aria-hidden="true" style={{ width: size, height: size, borderRadius: Math.round(size * 0.3), background: APPS[id].color,
      color: '#fff', display: 'grid', placeItems: 'center', flex: 'none' }}>
      <Icon name={APPS[id].icon} size={Math.round(size * 0.55)} />
    </span>
  )
}

const ROW_RESET = { width: '100%', border: 0, background: 'none', font: 'inherit', textAlign: 'left', cursor: 'pointer' } as const
const badgeText = (n: number) => (n > 99 ? '99+' : String(n))
const unreadText = (n: number) =>
  n > 1 ? t('{n} commentaires ou messages non lus', { n }) : t('{n} commentaire ou message non lu', { n })

/** Pastille de l'app ouverte, avec le point des non lus. */
function Tile({ id, size, dot }: { id: AppId; size?: number; dot: boolean }) {
  return (
    <span style={{ position: 'relative', display: 'inline-flex', flex: 'none' }}>
      <AppMark id={id} size={size} />
      {dot && <span className="me-dot me-badge" aria-hidden="true" style={{ top: -3, right: -3 }} />}
    </span>
  )
}

function AppList({ ids, current, unread, onPick, onClose }: {
  ids: AppId[]; current: AppId; unread: number; onPick: (id: AppId) => void; onClose: () => void
}) {
  return (
    <nav className="gearmenu" aria-label={t('Tes apps')}>
      {ids.map(id => (
        <button key={id} type="button" className="gearmenu-item" style={ROW_RESET} aria-current={id === current ? 'true' : undefined}
                onClick={() => onPick(id)}>
          <AppMark id={id} />
          <span className="grow strong ellipsis">{APPS[id].name}</span>
          {id === 'community' && unread > 0 && <span className="nav-badge" aria-label={unreadText(unread)}>{badgeText(unread)}</span>}
          {id === current && <><Icon name="check" /><span className="sr-only">{t('(ouverte)')}</span></>}
        </button>
      ))}
      <Link to="/reglages/apps" className="gearmenu-item" onClick={onClose}>
        <span className="gearmenu-ic"><Icon name="settings" size={18} /></span>
        <span className="grow">{t('Réglages des apps')}</span>
      </Link>
    </nav>
  )
}

/** `side` : haut de la barre latérale (ordinateur) ; `header` : en-tête (téléphone). Rien sous 2 apps. `current` :
 *  l'app ouverte, choisie par la coque ; `unread` : commentaires et messages non lus. */
export function Launcher({ variant, current, unread }: { variant: 'side' | 'header'; current: AppId; unread: number }) {
  const { config } = useSession()
  const apps = config?.apps
  const { pathname } = useLocation()
  const go = useNavigate()
  const { save } = useAppsPrefs()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const pageChanged = useChanged(pathname)
  if (pageChanged) setOpen(false)
  useEffect(() => {
    if (!open || variant !== 'side') return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open, variant])
  if (!showLauncher(apps)) return null

  const pick = (id: AppId) => {
    setOpen(false)
    go(APPS[id].siteHome)
    save({ last: id }).catch(() => {})
  }
  const shown = launcherHas(apps, 'community') ? unread : 0
  const dot = shown > 0 && current !== 'community'
  const list = <AppList ids={launcherApps(apps)} current={current} unread={shown} onPick={pick} onClose={() => setOpen(false)} />
  const app = APPS[current].name
  const label = !dot ? t('Changer d’app (ouverte : {app})', { app })
    : shown > 1 ? t('Changer d’app (ouverte : {app}, {n} commentaires ou messages non lus)', { app, n: shown })
    : t('Changer d’app (ouverte : {app}, {n} commentaire ou message non lu)', { app, n: shown })

  if (variant === 'header') {
    return (
      <>
        <button type="button" className="btn btn-ghost row-nw" style={{ gap: 2, padding: '4px 6px', minHeight: 44 }}
                aria-haspopup="dialog" aria-expanded={open} aria-label={label} onClick={() => setOpen(true)}>
          <Tile id={current} size={28} dot={dot} /><Icon name="down" size={14} />
        </button>
        {open && <Sheet title={t('Tes apps')} onClose={() => setOpen(false)}>{list}</Sheet>}
      </>
    )
  }
  return (
    <div ref={box} style={{ position: 'relative', marginBottom: 6 }}>
      <button type="button" className="gearmenu-item" style={ROW_RESET} aria-haspopup="menu" aria-expanded={open}
              aria-label={label} onClick={() => setOpen(o => !o)}>
        <Tile id={current} dot={dot} />
        <span className="grow strong ellipsis">{APPS[current].name}</span>
        <Icon name="down" size={14} />
      </button>
      {open && <div className="menu-pop" style={{ left: 0, right: 'auto', width: '100%' }}>{list}</div>}
    </div>
  )
}
