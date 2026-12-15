// Administration → User stories (/admin/user-stories) : le carnet des fonctionnalités qu'on imagine mais qu'on ne
// fait pas tout de suite. Une story = un titre, le récit (« En tant que…, je veux…, afin de… »), des détails en
// Markdown (contexte, solution envisagée, limites), un domaine (tiktok, planning…), un état et une priorité.
// Outil interne : rien n'est visible des utilisateurs.
// Trois vues (gardées dans ce navigateur) : tableau par état (glisser une carte dans une autre colonne change son
// état, sur ordinateur), liste, et « Historique » (fil des changements de toutes les stories). Rédaction en pleine
// page : /admin/user-stories/nouvelle et /admin/user-stories/:id, avec, pour une story existante, son suivi de ticket
// (frise des changements, commentaires, fichiers joints : StoryTicket.tsx).
// Suivi en direct (02/12/2026) : l'historique est relu toutes les 5 s tant que l'onglet est visible ; un changement,
// d'une personne ou de Claude par le jeton de service (routine), recharge le tableau et la story ouverte.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { type StoryEvent, type StoryFields, type StoryPriority, type StoryStatus, type UserStory } from '../../../lib/admin-public-api'
import { createUserStory, deleteUserStory, getUserStories, updateUserStory } from '../api'
import { changedFields, followForm, touchedStories } from './stories-live'
import { SearchBox } from '../../../ui/list'
import { Empty, Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { locale, t } from '../../../lib/i18n'
import { NewsBody } from '../../espace/news'
import { useSaved } from '../../espace/settings'
import { AdminHead, BackTo, Pill, errorText, toneColor, useAdmin, useLocalPref, useSaveShortcut } from '../shared'
import {
  STORY_PRIORITIES as PRIORITIES, STORY_PRIORITY_LABEL as PRIORITY_LABEL, STORY_PRIORITY_TONE as PRIORITY_TONE,
  STORY_STATUSES as STATUSES, STORY_STATUS_LABEL as STATUS_LABEL, STORY_STATUS_TONE as STATUS_TONE,
} from './stories-meta'
import { HistoryFeed, LiveStrip, StoryTicket, useLiveHistory } from './StoryTicket'

type View = 'board' | 'list' | 'history'
type Bump = { n: number; refs: number[] }
const LIST = '/admin/user-stories'
/** Noms des champs (alerte de modification concurrente). */
const FIELD_LABEL: Record<string, string> = { title: 'Titre', story: 'Récit', details: 'Détails', area: 'Domaine', status: 'État', priority: 'Priorité' }
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' })
const longDay = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

/** Rédaction d'une user story, en pleine page : texte à gauche, état et classement à droite (dessous sur téléphone). */
function Editor({ item, areas, onSaved, bump }: { item: UserStory | null; areas: string[]; onSaved: (s: UserStory | null, id?: number) => void; bump: Bump }) {
  const run = useAdmin()
  const nav = useNavigate()
  const initial = useMemo(() => ({
    title: item?.title || '', story: item?.story || '', details: item?.details || '', area: item?.area || '',
    status: (item?.status || 'idea') as StoryStatus, priority: (item?.priority || 'medium') as StoryPriority,
  }), [item])
  const [f, setF] = useState(initial)
  const fRef = useRef(f)
  useLayoutEffect(() => { fRef.current = f })
  // Story changée ailleurs (Claude, un autre onglet) pendant qu'on la regarde : chaque champ non touché suit la
  // nouvelle version ; un champ modifié ici reste le sien (signalé s'il a aussi changé ailleurs). L'enregistrement
  // n'envoie que les champs modifiés : il ne défait pas l'état ou la priorité que Claude vient de changer.
  const shown = useRef(initial)
  const [conflicts, setConflicts] = useState<string[]>([])
  useEffect(() => {
    const before = shown.current
    if (before === initial) return
    shown.current = initial
    const { next, conflicts: clash } = followForm(fRef.current, before, initial)
    setF(next)
    if (clash.length) setConflicts(cur => [...new Set([...cur, ...clash])])
  }, [initial])
  const [tab, setTab] = useState<'write' | 'preview'>(item?.details ? 'preview' : 'write')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const dirty = JSON.stringify(f) !== JSON.stringify(initial)
  const ready = !!(f.title.trim() && f.story.trim())
  const save = useCallback(async () => {
    if (!ready || busy) return
    setBusy(true); setErr('')
    const fields = (item ? changedFields(f, initial) : { ...f, details: f.details || null, area: f.area.trim() || null }) as StoryFields
    if (item && !Object.keys(fields).length) { onSaved(item); return }
    try { onSaved(await run(() => item ? updateUserStory(item.id, fields) : createUserStory(fields))) }
    catch (e) { setErr(errorText(e)); setBusy(false) }
  }, [f, initial, ready, busy, item, run, onSaved])
  useSaveShortcut(save)
  const submit = (e: FormEvent) => { e.preventDefault(); save() }
  const remove = async () => {
    if (!item || !await confirmDialog({ message: t('Supprimer cette user story ?'), confirmLabel: t('Supprimer'), danger: true })) return
    setBusy(true)
    try { await run(() => deleteUserStory(item.id)); onSaved(null, item.id) } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  const cancel = async () => {
    if (dirty && !await confirmDialog({ message: t('Quitter sans enregistrer ? Les modifications seront perdues.'), confirmLabel: t('Quitter'), danger: true })) return
    nav(LIST)
  }
  const otherAreas = areas.filter(a => a !== f.area.trim())
  return (
    <form className="adm-page" onSubmit={submit}>
      <BackTo to={LIST} label={t('User stories')} />
      <h1 className="sr-only">{item ? t('Modifier la user story') : t('Ajouter une user story')}</h1>
      {err && <Msg kind="err">{err}</Msg>}
      {conflicts.length > 0 && (
        <Msg kind="info">{t('Cette story a été modifiée ailleurs pendant votre rédaction ({fields}) : vos valeurs seront enregistrées à la place.', { fields: conflicts.map(k => t(FIELD_LABEL[k] || k)).join(', ') })}</Msg>
      )}
      <div className="adm-editor">
        <div className="adm-editor-main">
          <section className="card adm-paper">
            <div className="row" style={{ gap: 8 }}>
              <Pill tone={STATUS_TONE[f.status]} dot>{t(STATUS_LABEL[f.status])}</Pill>
              <Pill tone={PRIORITY_TONE[f.priority]}>{t('Priorité {p}', { p: t(PRIORITY_LABEL[f.priority]).toLowerCase() })}</Pill>
              {f.area.trim() && <span className="adm-tag">#{f.area.trim()}</span>}
            </div>
            <label className="sr-only" htmlFor="story-title">{t('Titre')}</label>
            <textarea id="story-title" className="adm-title-input" rows={1} value={f.title} maxLength={200} required autoFocus={!item}
                      placeholder={t('Titre de la user story')} onChange={e => setF({ ...f, title: e.target.value.replaceAll('\n', ' ') })} />
            <label className="field adm-story-field">{t('Récit')}
              <textarea className="input textarea adm-story" value={f.story} maxLength={2000} required
                        placeholder={t('En tant que…, je veux…, afin de…')} onChange={e => setF({ ...f, story: e.target.value })} />
            </label>
            <div className="field">
              <div className="field-row">
                <span>{t('Détails')}</span>
                <Seg<'write' | 'preview'> label={t('Détails')} value={tab} onChange={setTab}
                                          options={[['write', t('Écrire')], ['preview', t('Aperçu')]]} />
              </div>
              {tab === 'preview'
                ? <div className="adm-md-preview">{f.details.trim() ? <NewsBody text={f.details} /> : <span className="muted">{t('Aucun détail.')}</span>}</div>
                : <textarea className="input textarea admin-md" value={f.details} maxLength={20000} onChange={e => setF({ ...f, details: e.target.value })}
                            placeholder={t('## Contexte\n…\n\n## Solution envisagée\n…\n\n## Limites\n…')} />}
              <span className="field-hint">{t('Contexte, solution envisagée, limites. Markdown : ## titre, **gras**, - liste.')}</span>
            </div>
          </section>
          {item && <StoryTicket storyId={item.id} bump={bump} />}
        </div>
        <aside className="adm-editor-side">
          <section className="card col adm-side-card" aria-labelledby="st-status">
            <h2 id="st-status" className="adm-side-title">{t('État')}</h2>
            <div className="adm-radios" role="radiogroup" aria-labelledby="st-status">
              {STATUSES.map(s => (
                <button key={s} type="button" role="radio" aria-checked={f.status === s} onClick={() => setF({ ...f, status: s })}>
                  <i style={{ background: toneColor(STATUS_TONE[s]) }} aria-hidden="true" />{t(STATUS_LABEL[s])}
                  {f.status === s && <Icon name="check" size={16} />}
                </button>
              ))}
            </div>
          </section>
          <section className="card col adm-side-card" aria-labelledby="st-class">
            <h2 id="st-class" className="adm-side-title">{t('Classement')}</h2>
            <div className="field"><span>{t('Priorité')}</span>
              <Seg<StoryPriority> label={t('Priorité')} value={f.priority} onChange={priority => setF({ ...f, priority })}
                                  options={PRIORITIES.map(p => [p, t(PRIORITY_LABEL[p])])} />
            </div>
            <label className="field">{t('Domaine')}
              <input className="input" value={f.area} maxLength={40} list="story-areas" onChange={e => setF({ ...f, area: e.target.value })}
                     placeholder="tiktok, instagram, planning…" />
              <datalist id="story-areas">{areas.map(a => <option key={a} value={a} />)}</datalist>
            </label>
            {otherAreas.length > 0 && (
              <div className="chips chips-wrap" role="group" aria-label={t('Domaines déjà utilisés')}>
                {otherAreas.map(a => <button key={a} type="button" className="chip chip-sm adm-chip-btn" onClick={() => setF({ ...f, area: a })}>#{a}</button>)}
              </div>
            )}
          </section>
          {item && <p className="tiny muted adm-side-meta">{t('Créée le {date}, modifiée le {updated}.', { date: longDay(item.created_at), updated: longDay(item.updated_at) })}</p>}
        </aside>
      </div>
      <div className="actionbar adm-actionbar">
        <span className="small muted only-desktop">{dirty ? t('Modifications non enregistrées') : t('Ctrl+S pour enregistrer')}</span>
        <div className="row-nw adm-actionbar-btns">
          {item && <button type="button" className="btn btn-ghost btn-danger icon-btn" disabled={busy} onClick={remove} aria-label={t('Supprimer')} title={t('Supprimer')}><Icon name="trash" /></button>}
          <button type="button" className="btn" disabled={busy} onClick={cancel}>{t('Annuler')}</button>
          <button className="btn btn-primary" disabled={busy || !ready}>{item ? t('Enregistrer') : t('Ajouter')}</button>
        </div>
      </div>
    </form>
  )
}

/** Carte d'une story (tableau) ; glissable sur ordinateur. */
function Card({ x, onDrag }: { x: UserStory; onDrag: (id: number | null) => void }) {
  const start = (e: DragEvent) => { e.dataTransfer.setData('text/plain', String(x.id)); e.dataTransfer.effectAllowed = 'move'; onDrag(x.id) }
  return (
    <Link to={`${LIST}/${x.id}`} className={`adm-kcard prio-${x.priority}`} draggable onDragStart={start} onDragEnd={() => onDrag(null)}>
      <span className="adm-kcard-title">{x.title}</span>
      <span className="adm-kcard-story">{x.story}</span>
      <span className="adm-kcard-foot">
        <Pill tone={PRIORITY_TONE[x.priority]}>{t(PRIORITY_LABEL[x.priority])}</Pill>
        {x.area && <span className="adm-tag">#{x.area}</span>}
        <span className="tiny muted adm-kcard-date">{day(x.updated_at)}</span>
      </span>
    </Link>
  )
}

/** Tableau par état : une colonne par état ; on y dépose une carte pour changer son état. */
function Board({ items, onMove }: { items: UserStory[]; onMove: (id: number, s: StoryStatus) => void }) {
  const [drag, setDrag] = useState<number | null>(null)
  const [over, setOver] = useState<StoryStatus | null>(null)
  const drop = (e: DragEvent, s: StoryStatus) => {
    e.preventDefault()
    const id = Number(e.dataTransfer.getData('text/plain')) || drag
    setOver(null); setDrag(null)
    if (id) onMove(id, s)
  }
  return (
    <div className={`adm-board${drag ? ' dragging' : ''}`}>
      {STATUSES.map(s => {
        const col = items.filter(x => x.status === s)
        return (
          <section key={s} className={`adm-col${over === s ? ' over' : ''}${s === 'done' || s === 'dropped' ? ' adm-col-closed' : ''}`} aria-labelledby={`col-${s}`}
                   onDragOver={e => { if (drag) { e.preventDefault(); setOver(s) } }} onDragLeave={() => setOver(o => (o === s ? null : o))} onDrop={e => drop(e, s)}>
            <h2 id={`col-${s}`} className="adm-col-head">
              <i style={{ background: toneColor(STATUS_TONE[s]) }} aria-hidden="true" />{t(STATUS_LABEL[s])}<span className="adm-count">{col.length}</span>
            </h2>
            <div className="adm-col-body">
              {col.map(x => <Card key={x.id} x={x} onDrag={setDrag} />)}
              {!col.length && <p className="adm-col-empty">{drag ? t('Déposer ici') : t('Rien ici')}</p>}
            </div>
          </section>
        )
      })}
    </div>
  )
}

/** Liste : une ligne par story, état en tête. */
function List({ items }: { items: UserStory[] }) {
  return (
    <div className="card card-flush adm-rows">
      {items.map(x => (
        <Link key={x.id} to={`${LIST}/${x.id}`} className="adm-row adm-story-row">
          <span className="adm-row-state"><Pill tone={STATUS_TONE[x.status]} dot>{t(STATUS_LABEL[x.status])}</Pill></span>
          <span className="adm-row-main">
            <span className="strong ellipsis">{x.title}</span>
            <span className="small muted clamp2">{x.story}</span>
          </span>
          <span className="adm-row-meta">
            <Pill tone={PRIORITY_TONE[x.priority]}>{t(PRIORITY_LABEL[x.priority])}</Pill>
            {x.area && <span className="adm-tag">#{x.area}</span>}
            <span className="tiny muted">{day(x.updated_at)}</span>
          </span>
          <Icon name="right" size={16} />
        </Link>
      ))}
    </div>
  )
}

export default function AdminStoriesPage() {
  const run = useAdmin()
  const nav = useNavigate()
  const { id } = useParams()
  const [items, setItems] = useState<UserStory[] | null>(null)
  const [err, setErr] = useState('')
  const [view, setView] = useLocalPref<View>('cm-admin-stories-view', 'board')
  const [status, setStatus] = useState<StoryStatus | ''>('')
  const [area, setArea] = useState('')
  const [prio, setPrio] = useState<StoryPriority | ''>('')
  const [q, setQ] = useState('')
  const [ok, saved] = useSaved()
  const [bump, setBump] = useState<Bump>({ n: 0, refs: [] })
  const reload = useCallback(() => run(getUserStories).then(setItems), [run])
  useEffect(() => { reload().catch(e => setErr(errorText(e))) }, [reload])
  // Changements reçus en direct : tableau relu (sans fenêtre de re-vérification), story ouverte relue.
  const onLive = useCallback((events: StoryEvent[]) => {
    getUserStories().then(setItems).catch(() => { /* la liste locale reste ; prochain essai au prochain changement */ })
    setBump(b => ({ n: b.n + 1, refs: touchedStories(events) }))
  }, [])
  const live = useLiveHistory(onLive)
  const counts = useMemo(() => {
    const c = Object.fromEntries(STATUSES.map(s => [s, 0])) as Record<StoryStatus, number>
    for (const x of items || []) c[x.status]++
    return c
  }, [items])
  const areas = useMemo(() => [...new Set((items || []).map(x => x.area).filter((a): a is string => !!a))].sort(), [items])
  // La liste se recharge après chaque enregistrement : l'ordre (priorité, puis dernière modification) est celui de l'API.
  const onSaved = useCallback((s: UserStory | null, removed?: number) => {
    setItems(list => {
      const rest = (list || []).filter(x => x.id !== (s?.id ?? removed))
      return s ? [s, ...rest] : rest
    })
    ok()
    nav(LIST)
    reload().catch(() => { /* la liste locale reste juste */ })
  }, [nav, ok, reload])

  if (id) {
    const item = id === 'nouvelle' ? null : items?.find(x => String(x.id) === id)
    if (id !== 'nouvelle' && !items) return err ? <Msg kind="err">{err}</Msg> : <div className="adm-page"><Skeleton h={48} style={{ maxWidth: 320 }} /><Skeleton h={420} /></div>
    if (item === undefined) {
      return <Empty title={t('User story introuvable')} icon="list"><Link to={LIST}>{t('Retour aux user stories')}</Link></Empty>
    }
    return <Editor key={id} item={item} areas={areas} onSaved={onSaved} bump={bump} />
  }

  const move = async (sid: number, s: StoryStatus) => {
    const before = items?.find(x => x.id === sid)
    if (!before || before.status === s) return
    setItems(list => (list || []).map(x => (x.id === sid ? { ...x, status: s } : x)))
    try {
      const next = await run(() => updateUserStory(sid, { status: s }))
      setItems(list => (list || []).map(x => (x.id === sid ? next : x)))
      ok()
    } catch (e) {
      setItems(list => (list || []).map(x => (x.id === sid ? before : x)))
      setErr(errorText(e))
    }
  }

  const needle = q.trim().toLowerCase()
  const filtered = (items || []).filter(x => (!area || x.area === area) && (!prio || x.priority === prio)
    && (!needle || `${x.title} ${x.story} ${x.details || ''} ${x.area || ''}`.toLowerCase().includes(needle)))
  const shown = view === 'list' ? filtered.filter(x => !status || x.status === status) : filtered
  const total = items?.length ?? 0
  const history = view === 'history'
  const filtering = !history && !!(area || prio || needle || (view === 'list' && status))
  return (
    <>
      <AdminHead title={t('User stories')} action={items && total > 0 && (
        <Link to={`${LIST}/nouvelle`} className="btn btn-primary"><Icon name="plus" />{t('Ajouter une user story')}</Link>
      )}>{t('Les fonctionnalités imaginées, suivies comme des tickets : état, commentaires, fichiers, historique en direct. Visible des seuls administrateurs.')}</AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <div className="adm-board"><Skeleton h={260} n={4} /></div>}
      {items && total === 0 && (
        <Empty title={t('Aucune user story')} icon="list">
          <p style={{ margin: '0 0 12px' }}>{t('Notez ici une idée de fonctionnalité pour plus tard : le besoin, la solution envisagée, ses limites.')}</p>
          <Link to={`${LIST}/nouvelle`} className="btn btn-primary"><Icon name="plus" />{t('Ajouter une user story')}</Link>
        </Empty>
      )}
      {items && total > 0 && (
        <div className="adm-toolbar">
          <div className="adm-toolbar-search">
            {!history && <SearchBox value={q} onChange={setQ} label={t('Chercher une user story')} placeholder={t('Chercher une user story')} />}
            <div className="seg adm-view" role="group" aria-label={t('Affichage')}>
              <button type="button" aria-pressed={view === 'board'} onClick={() => setView('board')} aria-label={t('Tableau')} title={t('Tableau')}><Icon name="grid" size={16} /></button>
              <button type="button" aria-pressed={view === 'list'} onClick={() => setView('list')} aria-label={t('Liste')} title={t('Liste')}><Icon name="list" size={16} /></button>
              <button type="button" aria-pressed={history} onClick={() => setView('history')} aria-label={t('Historique')} title={t('Historique')}><Icon name="clock" size={16} /></button>
            </div>
          </div>
          {!history && <Seg<StoryPriority | ''> label={t('Priorité')} value={prio} onChange={setPrio}
                                   options={[['', t('Toutes priorités')], ...PRIORITIES.map(p => [p, t(PRIORITY_LABEL[p])] as [StoryPriority, string])]} />}
        </div>
      )}
      {items && total > 0 && !history && <LiveStrip h={live} onOpen={() => setView('history')} />}
      {items && total > 0 && !history && (areas.length > 1 || view === 'list') && (
        <div className="adm-filters">
          {view === 'list' && (
            <div className="chips" role="group" aria-label={t('Filtrer par état')}>
              <button type="button" className="chip" aria-pressed={!status} onClick={() => setStatus('')}>{t('Toutes')} <span className="fchip-n">{total}</span></button>
              {STATUSES.filter(s => counts[s]).map(s => (
                <button key={s} type="button" className="chip" aria-pressed={status === s} onClick={() => setStatus(status === s ? '' : s)}>
                  <i className="adm-dot" style={{ background: toneColor(STATUS_TONE[s]) }} aria-hidden="true" />{t(STATUS_LABEL[s])} <span className="fchip-n">{counts[s]}</span>
                </button>
              ))}
            </div>
          )}
          {areas.length > 1 && (
            <div className="chips" role="group" aria-label={t('Filtrer par domaine')}>
              {areas.map(a => (
                <button key={a} type="button" className="chip chip-tag" aria-pressed={area === a} onClick={() => setArea(area === a ? '' : a)}>#{a}</button>
              ))}
            </div>
          )}
        </div>
      )}
      {items && total > 0 && (history ? <HistoryFeed h={live} /> : view === 'board' ? <Board items={shown} onMove={move} /> : shown.length > 0 && <List items={shown} />)}
      {items && total > 0 && filtering && !shown.length && (
        <p className="small muted">{t('Aucune user story ne correspond.')} <button type="button" className="linkbtn small" onClick={() => { setQ(''); setArea(''); setPrio(''); setStatus('') }}>{t('Effacer les filtres')}</button></p>
      )}
      {view === 'board' && items && total > 0 && <p className="tiny muted only-desktop">{t('Glissez une carte dans une autre colonne pour changer son état.')}</p>}
      {saved}
    </>
  )
}
