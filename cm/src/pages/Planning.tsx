// Calendrier : le passé montre les vidéos réellement publiées sur les comptes (relevées chez TikTok,
// YouTube et Instagram, publiées ou non depuis Chapote, avec leurs chiffres) et l'évolution des
// abonnés jour par jour ; le futur montre les publications programmées.
// Mobile : vue Agenda (bande des 7 jours + liste). Ordinateur : vue Semaine en 7 colonnes. Mois partout.
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { SearchBox } from '../components/list'
import { NoAccount, useNoAccount } from '../components/NoAccount'
import { ExampleWeek, PlanningNudge } from '../components/StartChecklist'
import { PlatformLogo } from '../components/PlatformLogo'
import { PlanRow, useGroupOf, type Group_ } from './PlanningParts'
import { PublicationSheet } from './PublicationSheet'
import { frozenList, navOf } from './publication-nav.ts'
import { usePlanningMenu } from './PlanningMenu'
import { ForecastBlock } from './PlanningForecast'
import { readShown, saveShown } from '../forecast-logic'
import { Link, useLocation } from 'react-router-dom'
import {
  getCalendar, PLATFORM_LABEL,
  type CalendarDay, type CalendarItem, type Platform,
} from '../api'
import { chipPlatforms } from './accounts-logic'
import { Delta, Empty, Icon, Msg, Seg, Skeleton } from '../components/ui'
import { addDays, cap, dayKey, sameDay, short, startOfWeek } from '../format'
import { useChanged, useDesktop } from '../hooks'
import { useLoad, useRole, useSession } from '../session'
import { t, locale } from '../i18n'

type View = 'agenda' | 'day' | 'week' | 'month'
/** Filtre d'état, à choix multiple (aucun coché = tout) : failed = échec ; app = brouillon TikTok ou publication à
 *  finir à la main (dans l'app de la plateforme) ; done = publiée ; planned = non publiée (programmée ou en cours
 *  d'envoi, rien à faire). Mêmes règles que mobile/src/features/planning/calendar.ts. */
type Kind = 'failed' | 'app' | 'done' | 'planned'
const KINDS: Kind[] = ['failed', 'app', 'done', 'planned']
const KIND_LABEL: Record<Kind, string> = { failed: 'Échec', app: 'À finir dans l’app', done: 'Publié', planned: 'Non publié' }
const KIND_KEY = 'cm.planning.status.v3'   // .v3 : liste JSON (choix multiple, 03/12/2026) ; .v2 relu une fois

const isPlanned = (i: CalendarItem) => i.kind === 'target' && i.status !== 'PUBLISHED'   // brouillon TikTok : encore à publier
const itemKey = (i: CalendarItem) => `${i.kind}-${i.id}`
const needsAction = (i: CalendarItem) => i.kind === 'target' && (i.status === 'FAILED' || i.status === 'INBOX' || i.status === 'MANUAL')
const matchesKind = (i: CalendarItem, k: Kind) =>
  k === 'failed' ? i.kind === 'target' && i.status === 'FAILED'
    : k === 'app' ? i.kind === 'target' && (i.status === 'INBOX' || i.status === 'MANUAL')
    : k === 'done' ? !isPlanned(i) : isPlanned(i) && !needsAction(i)
/** Garde les publications dont au moins une plateforme correspond à l'un des états cochés (toutes ses plateformes
 *  restent affichées). Aucun coché : tout. */
function byKind(list: CalendarItem[], ks: Kind[]): CalendarItem[] {
  if (!ks.length) return list
  const keyOf = (i: CalendarItem) => i.group || itemKey(i)
  const hit = new Set(list.filter(i => ks.some(k => matchesKind(i, k))).map(keyOf))
  return list.filter(i => hit.has(keyOf(i)))
}
function storedKinds(): Kind[] {
  try {
    const raw = localStorage.getItem(KIND_KEY)
    if (raw) { const v = JSON.parse(raw); return Array.isArray(v) ? KINDS.filter(k => v.includes(k)) : [] }
    const old = localStorage.getItem('cm.planning.status.v2')
    return old === 'action' ? ['failed', 'app'] : old === 'done' ? ['done'] : old === 'planned' ? ['planned'] : []
  } catch { return [] }
}

/** Choix multiple des états (bouton + liste de cases). */
function StatusFilter({ value, onChange }: { value: Kind[]; onChange: (v: Kind[]) => void }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open])
  const label = value.length ? value.map(k => t(KIND_LABEL[k])).join(', ') : t('Tout')
  const toggle = (k: Kind) => onChange(value.includes(k) ? value.filter(x => x !== k) : KINDS.filter(x => x === k || value.includes(x)))
  return (
    <div ref={box} className="status-filter">
      <button type="button" className={`btn btn-sm${value.length ? ' is-on' : ''}`} aria-haspopup="true" aria-expanded={open}
              aria-label={t('État : {label}', { label })} onClick={() => setOpen(o => !o)}>
        <span className="ellipsis">{label}</span><Icon name="down" size={14} />
      </button>
      {open && (
        <div className="menu-pop status-pop" role="group" aria-label={t('États affichés')}>
          {KINDS.map(k => (
            <label key={k} className="menu-item check-item">
              <input type="checkbox" checked={value.includes(k)} onChange={() => toggle(k)} />{t(KIND_LABEL[k])}
            </label>
          ))}
          <button type="button" className="menu-item" disabled={!value.length} onClick={() => { onChange([]); setOpen(false) }}>{t('Tout afficher')}</button>
        </div>
      )}
    </div>
  )
}

function range(view: View, anchor: Date): [Date, Date] {
  if (view === 'month') {
    const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1)
    const start = startOfWeek(first)
    return [start, addDays(start, 42)]
  }
  if (view === 'day') {
    const d = new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate())
    return [d, addDays(d, 1)]
  }
  const s = startOfWeek(anchor)
  return [s, addDays(s, 7)]
}

/** Une vidéo au même moment sur plusieurs plateformes = un seul groupe. */
type Group = Group_ & { key: string; items: CalendarItem[]; at: string; title: string | null }
/** Version d'un Reel d'essai Instagram : les versions d'une même publication restent sur une seule ligne. */
const isTrial = (x: CalendarItem) => x.kind === 'target' && (x.variant_of != null || !!(x.options as { trial?: unknown } | undefined)?.trial)
function groupItems(list: CalendarItem[]): Group[] {
  const out: Group[] = []
  const at = new Map<string, number>()
  for (const i of [...list].sort((a, b) => a.at.localeCompare(b.at))) {
    const base = i.group || itemKey(i)
    let k = base, n = at.get(k), round = 0
    // Jamais deux vidéos du même compte dans un groupe ; regroupement par titre : 6 h d'écart au plus.
    while (n !== undefined && (out[n].items.some(x => x.platform === i.platform && x.account_id === i.account_id && !(isTrial(x) && isTrial(i)))
           || (base.startsWith('t') && Math.abs(new Date(i.at).getTime() - new Date(out[n].at).getTime()) > 6 * 3600e3))) {
      k = `${base}#${++round}`; n = at.get(k)
    }
    if (n === undefined) { at.set(k, out.length); out.push({ key: k, items: [i], at: i.at, title: i.title || null }) }
    else { const g = out[n]; g.items.push(i); if (!g.title && i.title) g.title = i.title }
  }
  return out.sort((a, b) => a.at.localeCompare(b.at))
}
function DayStats({ d }: { d: CalendarDay | undefined }) {
  if (!d || d.followers_delta == null || d.followers_delta === 0) return null
  return <span className="tiny strong"><Delta value={d.followers_delta} /> {t('abonnés')}</span>
}

export default function Planning() {
  const desktop = useDesktop()
  const flash = (useLocation().state as { flash?: string } | null)?.flash
  const { accounts } = useSession()
  const [view, setView] = useState<View>(desktop ? 'week' : 'agenda')
  const [anchor, setAnchor] = useState(() => new Date())
  const [selected, setSelected] = useState(() => dayKey(new Date()))
  const [platforms, setPlatforms] = useState<Platform[]>([])
  const [kind, setKindState] = useState<Kind[]>(storedKinds)
  const setKind = (k: Kind[]) => { setKindState(k); try { localStorage.setItem(KIND_KEY, JSON.stringify(k)) } catch { /* stockage refusé */ } }
  // Fiche ouverte et liste affichée derrière elle, figée à l'ouverture : la fiche passe d'une publication à sa voisine.
  const [open, setOpen] = useState<{ list: Group[]; current: Group } | null>(null)
  const groupOf = useGroupOf()
  const desktopChanged = useChanged(desktop)
  if (desktopChanged) setView(v => (desktop && v === 'agenda' ? 'week' : !desktop && (v === 'week' || v === 'day') ? 'agenda' : v))

  const [start, end] = useMemo(() => range(view, anchor), [view, anchor])
  // KPI prédictifs sous chaque publication (vue Jour et Agenda) : bouton éteint par défaut, retenu sur l'appareil.
  const [showFc, setShowFcState] = useState(() => readShown(typeof localStorage === 'undefined' ? null : localStorage))
  const setShowFc = (on: boolean) => { setShowFcState(on); saveShown(typeof localStorage === 'undefined' ? null : localStorage, on) }
  const fcOn = showFc && (view === 'day' || view === 'agenda')
  const cal = useLoad(s => getCalendar(s, start, end, undefined, fcOn), [start.getTime(), end.getTime(), fcOn])
  // Recherche (titre, légende) faite par le serveur, sur environ un an en arrière et six mois devant.
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => { const t = setTimeout(() => setSearch(input.trim()), 300); return () => clearTimeout(t) }, [input])
  const found = useLoad(s => (search ? getCalendar(s, addDays(new Date(), -365), addDays(new Date(), 180), search) : Promise.resolve(null)), [search])
  // Menu d'actions des cartes (« ⋯ », clic droit, clavier) : un seul ouvert à la fois ; planning relu après chaque action.
  const plan = usePlanningMenu({ onOpen: g => openSheet(g), onChanged: () => { cal.reload(); if (search) found.reload() } })
  const filters = (list: CalendarItem[]) => byKind(list
    .filter(i => !(i.kind === 'target' && i.status === 'CANCELLED'))
    .filter(i => !platforms.length || platforms.includes(i.platform)), kind)
  const results = useMemo(() => {
    if (!search || !found.data) return []
    const m = new Map<string, CalendarItem[]>()
    for (const i of filters(found.data.items)) { const k = dayKey(new Date(i.at)); m.set(k, [...(m.get(k) || []), i]) }
    return [...m.entries()].sort((a, b) => b[0].localeCompare(a[0]))   // la plus récente d'abord
  }, [search, found.data, platforms, kind]) // eslint-disable-line react-hooks/exhaustive-deps -- filters, recréée à chaque rendu, ne lit que platforms et kind, déjà au tableau

  const items = filters(cal.data?.items || [])
  const byDay = useMemo(() => {
    const m = new Map<string, CalendarItem[]>()
    for (const i of items) { const k = dayKey(new Date(i.at)); m.set(k, [...(m.get(k) || []), i]) }
    return m
  }, [items])
  const stats = useMemo(() => new Map((cal.data?.days || []).map(d => [d.day, d])), [cal.data])

  const noAccount = useNoAccount()
  const { canEdit } = useRole()
  const today = new Date()
  const week = Array.from({ length: 7 }, (_, i) => addDays(startOfWeek(anchor), i))
  const shift = (n: number) => {
    if (view === 'day') {                    // vue Jour : jour précédent / suivant
      const d = addDays(new Date(`${selected}T12:00:00`), n)
      setAnchor(d); setSelected(dayKey(d))
      return
    }
    setAnchor(a => view === 'month' ? new Date(a.getFullYear(), a.getMonth() + n, 1) : addDays(a, 7 * n))
    if (view !== 'month') setSelected(k => dayKey(addDays(new Date(`${k}T12:00:00`), 7 * n)))   // même jour, autre semaine
  }
  const label = view === 'day'
    ? cap(new Date(`${selected}T12:00:00`).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }))
    : view === 'month'
    ? cap(anchor.toLocaleDateString(locale(), { month: 'long', year: 'numeric' }))
    : `${week[0].toLocaleDateString(locale(), { day: 'numeric', month: 'short' })} – ${week[6].toLocaleDateString(locale(), { day: 'numeric', month: 'short' })}`
  const isCurrent = view === 'day' ? selected === dayKey(today) : view === 'month' ? anchor.getMonth() === today.getMonth() && anchor.getFullYear() === today.getFullYear()
    : sameDay(startOfWeek(anchor), startOfWeek(today))
  const goToday = () => { setAnchor(new Date()); setSelected(dayKey(new Date())) }
  const togglePlatform = (p: Platform) => setPlatforms(ps => ps.includes(p) ? ps.filter(x => x !== p) : [...ps, p])

  // Résumé de la période affichée.
  const done = items.filter(i => !isPlanned(i))
  const planned = items.filter(isPlanned)
  const periodViews = done.reduce((s, i) => s + (i.kind === 'video' ? i.views || 0 : 0), 0)
  const periodFollowers = (cal.data?.days || []).reduce((s, d) => s + (d.followers_delta || 0), 0)

  const jump = (k: string) => setSelected(k)
  // Publications affichées, dans l'ordre : résultats de la recherche, sinon les 7 jours (Semaine) ou le jour choisi.
  const shownGroups = (): Group[] => search ? results.flatMap(([, list]) => groupItems(list))
    : view === 'week' ? week.flatMap(d => groupItems(byDay.get(dayKey(d)) || []))
    : groupItems(byDay.get(selected) || [])
  const openSheet = (g: Group_) => setOpen(frozenList(shownGroups(), g))
  // Agenda (téléphone) : un seul jour affiché ; glisser à gauche / à droite = jour suivant / précédent.
  const goDay = (n: number) => {
    const d = addDays(new Date(`${selected}T12:00:00`), n)
    setSelected(dayKey(d))
    if (!week.some(w => sameDay(w, d))) setAnchor(d)          // autre semaine : elle est chargée
  }
  const touch = useRef<{ x: number; y: number } | null>(null)
  const onTouchStart = (e: React.TouchEvent) => { touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY } }
  const onTouchEnd = (e: React.TouchEvent) => {
    const t0 = touch.current
    touch.current = null
    if (!t0) return
    const dx = e.changedTouches[0].clientX - t0.x, dy = e.changedTouches[0].clientY - t0.y
    if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) goDay(dx < 0 ? 1 : -1)
  }

  const dayList = (k: string, date: Date) => {
    const list = byDay.get(k) || []
    return (
      <section key={k} id={`jour-${k}`} className="agenda-day" aria-label={date.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' })}>
        <div className={`agenda-day-head${sameDay(date, today) ? ' today' : ''}`}>
          <h2>{cap(date.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'short' }))}</h2>
          <DayStats d={stats.get(k)} />
        </div>
        {list.length === 0
          ? <p className="tiny muted" style={{ padding: '2px 2px 4px' }}>{date < today && !sameDay(date, today) ? t('Aucune publication') : t('Rien de prévu')}</p>
          : groupItems(list).map(gx => (
            <Fragment key={gx.key}>
              <PlanRow g={gx} group={groupOf(gx.items)} onOpen={openSheet} menu={plan.menu} />
              {fcOn && <ForecastBlock items={gx.items} />}
            </Fragment>
          ))}
      </section>
    )
  }

  if (noAccount) return (
    <>
      <div className="page-head"><div><h1>{t('Planning')}</h1></div></div>
      <NoAccount title={t('Connectez votre premier compte')} icon="calendar">
        {t('Le planning rassemble ce qui est publié sur vos comptes TikTok, YouTube, Instagram, Threads et Facebook, et ce qui va partir. Connectez un compte pour le remplir.')}
      </NoAccount>
    </>
  )

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Planning')}</h1>
        </div>
        <Seg label={t('Affichage')} value={view} onChange={setView}
             options={desktop ? [['day', t('Jour')], ['week', t('Semaine')], ['month', t('Mois')]] : [['agenda', t('Agenda')], ['month', t('Mois')]]} />
      </div>

      {flash && <Msg kind="ok">{flash}</Msg>}
      {plan.notice}
      {!search && <PlanningNudge />}

      <div className="cal-toolbar">
        <div className="cal-nav">
          <button type="button" className="btn icon-btn btn-sm" aria-label={view === 'month' ? t('Mois précédent') : view === 'day' ? t('Jour précédent') : t('Semaine précédente')} onClick={() => shift(-1)}><Icon name="left" /></button>
          <button type="button" className="btn icon-btn btn-sm" aria-label={view === 'month' ? t('Mois suivant') : view === 'day' ? t('Jour suivant') : t('Semaine suivante')} onClick={() => shift(1)}><Icon name="right" /></button>
          <span className="label">{label}</span>
          {(!isCurrent || selected !== dayKey(today)) && <button type="button" className="btn btn-sm" onClick={goToday}><Icon name="calendar" size={14} />{t('Aujourd’hui')}</button>}
        </div>
        <div className="cal-search"><SearchBox value={input} onChange={setInput} label={t('Rechercher une vidéo')} placeholder={t('Rechercher (titre, légende)')} /></div>
        <div className="row" style={{ gap: 8 }}>
          {(view === 'day' || view === 'agenda') && (
            <button type="button" className={`btn btn-sm fc-toggle${showFc ? ' is-on' : ''}`} aria-pressed={showFc}
                    title={t('KPI prédictifs sous chaque publication (lecture seule)')} onClick={() => setShowFc(!showFc)}>
              <Icon name="trend" size={14} />{t('Prévisions')}
            </button>
          )}
          <StatusFilter value={kind} onChange={setKind} />
          <button type="button" className="btn icon-btn btn-sm only-desktop" aria-label={t('Actualiser')} onClick={cal.reload}><Icon name="refresh" /></button>
        </div>
      </div>
      <div className="chips" role="group" aria-label={t('Plateformes')}>
        {chipPlatforms(accounts).map(p => (
          <button key={p} type="button" className="chip" aria-pressed={platforms.includes(p)} onClick={() => togglePlatform(p)}>
            <PlatformLogo platform={p} size={14} />{PLATFORM_LABEL[p]}
          </button>
        ))}
      </div>
      {search && (
        <section className="col" style={{ gap: 12 }} aria-label={t('Résultats de la recherche')} aria-busy={found.loading}>
          {found.error && <Msg kind="err">{found.error}</Msg>}
          {!found.data && found.loading && <Skeleton h={84} n={3} />}
          {found.data && (
            <p className="tiny muted" role="status" style={{ margin: 0 }}>
              {results.length ? t('{n} vidéo(s) pour « {search} »', { n: results.reduce((n, [, l]) => n + groupItems(l).length, 0), search }) : t('Aucune vidéo pour « {search} »', { search })}
            </p>
          )}
          {results.map(([k, list]) => (
            <section key={k} className="agenda-day" aria-label={new Date(`${k}T12:00:00`).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}>
              <div className="agenda-day-head"><h2>{cap(new Date(`${k}T12:00:00`).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'short', year: 'numeric' }))}</h2></div>
              {groupItems(list).map(gx => <PlanRow key={gx.key} g={gx} group={groupOf(gx.items)} onOpen={openSheet} menu={plan.menu} />)}
            </section>
          ))}
        </section>
      )}
      {!search && cal.data && (
          <span className="tiny muted row" style={{ gap: '4px 14px' }}>
            <span><b className="num" style={{ color: 'var(--text)' }}>{done.length}</b> {done.length > 1 ? t('publiées') : t('publiée')}</span>
            {periodViews > 0 && <span><b className="num" style={{ color: 'var(--text)' }}>{short(periodViews)}</b> {t('vues')}</span>}
            {periodFollowers !== 0 && <span><Delta value={periodFollowers} /> {t('abonnés')}</span>}
            <span><b className="num" style={{ color: 'var(--text)' }}>{planned.length}</b> {planned.length > 1 ? t('programmées') : t('programmée')}</span>
          </span>
        )}
      {/* Aucune publication du tout : une semaine type, sous l'en-tête du calendrier (le calendrier reste visible). */}
      {!search && isCurrent && canEdit && cal.data && items.length === 0 && <ExampleWeek canEdit={canEdit} />}

      {cal.error && <Msg kind="err">{cal.error}</Msg>}
      {!cal.data && cal.loading && <div className="col"><Skeleton h={56} /><Skeleton h={84} n={3} /></div>}

      {!search && cal.data && view === 'agenda' && (
        <>
          <div className="daystrip" role="group" aria-label={t('Jours de la semaine')}>
            {week.map(d => {
              const k = dayKey(d)
              const ps = [...new Set((byDay.get(k) || []).map(i => i.platform))]
              return (
                <button key={k} type="button" aria-pressed={selected === k} className={sameDay(d, today) ? 'today' : ''} onClick={() => jump(k)}
                        aria-label={d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric' })}>
                  {d.toLocaleDateString(locale(), { weekday: 'short' }).replace('.', '')}
                  <b>{d.getDate()}</b>
                  <span className="marks">{ps.map(p => <span key={p} className={`dot dot-${p}`} />)}</span>
                </button>
              )
            })}
          </div>
          <div className="agenda" onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
            {dayList(selected, new Date(`${selected}T12:00:00`))}
            <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => goDay(-1)}><Icon name="left" size={16} />{t('Jour précédent')}</button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => goDay(1)}>{t('Jour suivant')}<Icon name="right" size={16} /></button>
            </div>
          </div>
        </>
      )}

      {!search && cal.data && view === 'day' && (
        <div className="agenda" style={{ maxWidth: 760 }}>{dayList(selected, new Date(`${selected}T12:00:00`))}</div>
      )}

      {!search && cal.data && view === 'week' && (
        <div className="week">
          {week.map(d => {
            const k = dayKey(d)
            const list = byDay.get(k) || []
            const past = d < today && !sameDay(d, today)
            return (
              <section key={k} className={`week-col${sameDay(d, today) ? ' today' : ''}${past ? ' past' : ''}`}
                       aria-label={d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric' })}>
                <div className="week-head">
                  <h2>{d.toLocaleDateString(locale(), { weekday: 'short', day: 'numeric' })}</h2>
                  <DayStats d={stats.get(k)} />
                </div>
                {list.length === 0 ? <p className="tiny faint">{past ? t('Aucune publication') : t('Rien de prévu')}</p>
                  : groupItems(list).map(gx => <PlanRow key={gx.key} g={gx} group={groupOf(gx.items)} onOpen={openSheet} menu={plan.menu} />)}
                {!past && <Link to="/nouvelle" className="btn btn-sm btn-ghost" style={{ marginTop: 'auto', color: 'var(--muted)' }}><Icon name="plus" size={16} />{t('Programmer')}</Link>}
              </section>
            )
          })}
        </div>
      )}

      {!search && cal.data && view === 'month' && (
        <div className="grid-2">
          <div className="col" style={{ gap: 6 }}>
            <div className="month" aria-hidden="true">
              {week.map(d => <div key={d.getDay()} className="month-dow">{d.toLocaleDateString(locale(), { weekday: desktop ? 'long' : 'narrow' })}</div>)}
            </div>
            <div className="month" role="grid" aria-label={label}>
              {Array.from({ length: 42 }, (_, i) => addDays(start, i)).map(d => {
                const k = dayKey(d)
                const list = byDay.get(k) || []
                const views = list.reduce((s, x) => s + (x.kind === 'video' ? x.views || 0 : 0), 0)
                const dl = stats.get(k)?.followers_delta
                return (
                  <button key={k} type="button" role="gridcell" aria-pressed={selected === k}
                          className={`month-cell${d.getMonth() !== anchor.getMonth() ? ' out' : ''}${sameDay(d, today) ? ' today' : ''}`}
                          onClick={() => setSelected(k)} aria-label={t('{day} : {n} élément(s)', { day: d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }), n: list.length })}>
                    <span className="d">{d.getDate()}</span>
                    <span className="marks">{groupItems(list).slice(0, desktop ? 12 : 6).map(gx => <span key={gx.key} className="dot" style={{ background: 'var(--primary)', ...(gx.items.every(isPlanned) ? { opacity: .45 } : {}) }} />)}</span>
                    {desktop && views > 0 && <span className="mini">{t('{n} vues', { n: short(views) })}</span>}
                    {desktop && dl != null && dl !== 0 && <span className="mini"><Delta value={dl} /></span>}
                  </button>
                )
              })}
            </div>
          </div>
          <div className="col">
            {dayList(selected, new Date(`${selected}T12:00:00`))}
          </div>
        </div>
      )}

      {!search && cal.data && items.length === 0 && view !== 'month' && kind.length > 0 && (
        <Empty title={t('Rien pour ce filtre sur cette période')} icon="calendar">
          <button type="button" className="btn btn-sm" onClick={() => setKind([])}>{t('Tout afficher')}</button>
        </Empty>
      )}
      {!search && cal.data && items.length === 0 && view !== 'month' && kind.length === 0 && (
        <Empty title={t('Rien sur cette période')} icon="calendar">
          <p style={{ marginBottom: 14 }}>{t('Les vidéos publiées sur vos comptes apparaissent ici après le relevé des chiffres ; programmez la suite depuis Chapote.')}</p>
          <Link className="btn btn-primary" to="/nouvelle"><Icon name="plus" size={16} />{t('Nouvelle publication')}</Link>
        </Empty>
      )}

      {plan.view}
      {open && <PublicationSheet g={open.current} group={groupOf(open.current.items)} onClose={() => setOpen(null)}
                                 nav={navOf(open.list, open.current, current => setOpen({ list: open.list, current }))}
                                 onChanged={() => { setOpen(null); cal.reload() }} />}
    </>
  )
}
