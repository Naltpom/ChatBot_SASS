// Administration → User stories (/admin/user-stories) : le carnet des fonctionnalités qu'on imagine mais qu'on ne
// fait pas tout de suite. Une story = un titre, le récit (« En tant que…, je veux…, afin de… »), des détails en
// Markdown (contexte, solution envisagée, limites), un domaine (tiktok, planning…), un état et une priorité.
// Outil interne : rien n'est visible des utilisateurs. Filtres par état et par domaine, recherche à partir de 8.
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { createUserStory, deleteUserStory, getUserStories, updateUserStory, type StoryFields, type StoryPriority, type StoryStatus, type UserStory } from '../../api/admin'
import { SearchBox } from '../../components/list'
import { Empty, Icon, Msg, Seg, Sheet, Skeleton } from '../../components/ui'
import { confirmDialog } from '../../components/confirm'
import { locale, t } from '../../i18n'
import { NewsBody } from '../WhatsNew'
import { useSaved } from '../settings/shared'
import { AdminHead, BackToAdmin, errorText, useAdmin } from './shared'

const STATUS_LABEL: Record<StoryStatus, string> = {
  idea: 'Idée', planned: 'Prévue', in_progress: 'En cours', done: 'Faite', dropped: 'Abandonnée',
}
const STATUS_TONE: Record<StoryStatus, string> = { idea: 'muted', planned: 'warn', in_progress: 'warn', done: 'ok', dropped: 'danger' }
const PRIORITY_LABEL: Record<StoryPriority, string> = { high: 'Haute', medium: 'Moyenne', low: 'Basse' }
const STATUSES = Object.keys(STATUS_LABEL) as StoryStatus[]
const PRIORITIES = Object.keys(PRIORITY_LABEL) as StoryPriority[]
const SEARCH_FROM = 8
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

function Editor({ item, areas, onClose, onSaved }: {
  item: UserStory | null; areas: string[]; onClose: () => void; onSaved: (s: UserStory | null, id?: number) => void
}) {
  const run = useAdmin()
  const [f, setF] = useState({
    title: item?.title || '', story: item?.story || '', details: item?.details || '', area: item?.area || '',
    status: (item?.status || 'idea') as StoryStatus, priority: (item?.priority || 'medium') as StoryPriority,
  })
  const [preview, setPreview] = useState(!!item?.details)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setErr('')
    const fields: StoryFields = { ...f, details: f.details || null, area: f.area || null }
    try { onSaved(await run(() => item ? updateUserStory(item.id, fields) : createUserStory(fields))) }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!item || !await confirmDialog({ message: t('Supprimer cette user story ?'), confirmLabel: t('Supprimer'), danger: true })) return
    setBusy(true)
    try { await run(() => deleteUserStory(item.id)); onSaved(null, item.id) } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  const ready = f.title.trim() && f.story.trim()
  return (
    <Sheet title={item ? t('Modifier la user story') : t('Ajouter une user story')} onClose={onClose} labelledBy="story-edit-title">
      <form className="col" style={{ gap: 14 }} onSubmit={submit}>
        {err && <Msg kind="err">{err}</Msg>}
        <label className="field">{t('Titre')}<input className="input" value={f.title} maxLength={200} onChange={e => setF({ ...f, title: e.target.value })} required autoFocus={!item} /></label>
        <label className="field">{t('Récit')}
          <textarea className="input textarea" value={f.story} maxLength={2000} onChange={e => setF({ ...f, story: e.target.value })} required
                    placeholder={t('En tant que…, je veux…, afin de…')} />
        </label>
        <div className="field">
          <div className="field-row"><span>{t('Détails')}</span>
            <button type="button" className="linkbtn small" onClick={() => setPreview(p => !p)}>{preview ? t('Modifier') : t('Aperçu')}</button></div>
          {preview ? <div className="card news-card admin-preview" style={{ fontWeight: 400 }}>{f.details.trim() ? <NewsBody text={f.details} /> : <span className="muted">{t('Aucun détail.')}</span>}</div>
            : <textarea className="input textarea admin-md" value={f.details} maxLength={20000} onChange={e => setF({ ...f, details: e.target.value })} />}
          <span className="field-hint">{t('Contexte, solution envisagée, limites. Markdown : ## titre, **gras**, - liste.')}</span>
        </div>
        <label className="field">{t('Domaine')}
          <input className="input" value={f.area} maxLength={40} list="story-areas" onChange={e => setF({ ...f, area: e.target.value })}
                 placeholder="tiktok, instagram, planning…" style={{ maxWidth: 260 }} />
          <datalist id="story-areas">{areas.map(a => <option key={a} value={a} />)}</datalist>
        </label>
        <div className="field"><span>{t('État')}</span>
          <Seg<StoryStatus> label={t('État')} value={f.status} onChange={status => setF({ ...f, status })}
                            options={STATUSES.map(s => [s, t(STATUS_LABEL[s])])} />
        </div>
        <div className="field"><span>{t('Priorité')}</span>
          <Seg<StoryPriority> label={t('Priorité')} value={f.priority} onChange={priority => setF({ ...f, priority })}
                              options={PRIORITIES.map(p => [p, t(PRIORITY_LABEL[p])])} />
        </div>
        <div className="row admin-actions">
          <button className="btn btn-primary" disabled={busy || !ready}>{item ? t('Enregistrer') : t('Ajouter')}</button>
          {item && <button type="button" className="btn btn-ghost btn-danger" disabled={busy} onClick={remove}><Icon name="trash" size={16} />{t('Supprimer')}</button>}
        </div>
        {item && <span className="tiny muted">{t('Créée le {date}, modifiée le {updated}.', { date: day(item.created_at), updated: day(item.updated_at) })}</span>}
      </form>
    </Sheet>
  )
}

export default function AdminStoriesPage() {
  const run = useAdmin()
  const [items, setItems] = useState<UserStory[] | null>(null)
  const [err, setErr] = useState('')
  const [editing, setEditing] = useState<UserStory | 'new' | null>(null)
  const [status, setStatus] = useState<StoryStatus | ''>('')
  const [area, setArea] = useState('')
  const [q, setQ] = useState('')
  const [ok, saved] = useSaved()
  useEffect(() => { run(getUserStories).then(setItems).catch(e => setErr(errorText(e))) }, [run])
  const counts = useMemo(() => {
    const c = Object.fromEntries(STATUSES.map(s => [s, 0])) as Record<StoryStatus, number>
    for (const x of items || []) c[x.status]++
    return c
  }, [items])
  const areas = useMemo(() => [...new Set((items || []).map(x => x.area).filter((a): a is string => !!a))].sort(), [items])
  const needle = q.trim().toLowerCase()
  const shown = (items || []).filter(x => (!status || x.status === status) && (!area || x.area === area)
    && (!needle || `${x.title} ${x.story} ${x.details || ''} ${x.area || ''}`.toLowerCase().includes(needle)))
  const onSaved = (s: UserStory | null, removed?: number) => {
    setEditing(null)
    ok()
    // La liste se recharge : l'ordre (priorité, puis dernière modification) est celui de l'API.
    setItems(list => {
      const rest = (list || []).filter(x => x.id !== (s?.id ?? removed))
      return s ? [s, ...rest] : rest
    })
    run(getUserStories).then(setItems).catch(() => { /* la liste locale reste juste */ })
  }
  const total = items?.length ?? 0
  return (
    <>
      <BackToAdmin />
      <AdminHead title={t('User stories')} action={items && total > 0 && (
        <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}><Icon name="plus" />{t('Ajouter une user story')}</button>
      )}>{t('Les fonctionnalités imaginées qu’on ne fait pas tout de suite. Visible des seuls administrateurs.')}</AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <Skeleton h={72} n={3} />}
      {items && total === 0 && (
        <Empty title={t('Aucune user story')} icon="list">
          <p style={{ margin: '0 0 12px' }}>{t('Notez ici une idée de fonctionnalité pour plus tard : le besoin, la solution envisagée, ses limites.')}</p>
          <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}><Icon name="plus" />{t('Ajouter une user story')}</button>
        </Empty>
      )}
      {total >= SEARCH_FROM && <SearchBox value={q} onChange={setQ} label={t('Chercher une user story')} placeholder={t('Chercher une user story')} />}
      {total > 1 && (
        <div className="chips" role="group" aria-label={t('Filtrer par état')}>
          <button type="button" className="chip" aria-pressed={!status} onClick={() => setStatus('')}>{t('Toutes')} <span className="fchip-n">{total}</span></button>
          {STATUSES.filter(s => counts[s]).map(s => (
            <button key={s} type="button" className="chip" aria-pressed={status === s} onClick={() => setStatus(status === s ? '' : s)}>
              {t(STATUS_LABEL[s])} <span className="fchip-n">{counts[s]}</span>
            </button>
          ))}
        </div>
      )}
      {areas.length > 1 && (
        <div className="chips" role="group" aria-label={t('Filtrer par domaine')}>
          {areas.map(a => (
            <button key={a} type="button" className="chip" aria-pressed={area === a} onClick={() => setArea(area === a ? '' : a)}>{a}</button>
          ))}
        </div>
      )}
      {items && total > 0 && (
        <div className="card card-flush set-list admin-news">
          {shown.map(x => (
            <button key={x.id} type="button" className="set-row" onClick={() => setEditing(x)}>
              <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
                <span className="strong ellipsis">{x.title}</span>
                <span className="tiny muted ellipsis">{[x.area, t('Priorité {p}', { p: t(PRIORITY_LABEL[x.priority]).toLowerCase() }), day(x.updated_at)].filter(Boolean).join(' · ')}</span>
              </span>
              <span className={`status status-${STATUS_TONE[x.status]}`}>{t(STATUS_LABEL[x.status])}</span>
              <Icon name="right" size={16} />
            </button>
          ))}
          {!shown.length && <p className="small muted" style={{ padding: '12px 16px', margin: 0 }}>{t('Aucune user story ne correspond.')}</p>}
        </div>
      )}
      {editing && <Editor item={editing === 'new' ? null : editing} areas={areas} onClose={() => setEditing(null)} onSaved={onSaved} />}
      {saved}
    </>
  )
}
