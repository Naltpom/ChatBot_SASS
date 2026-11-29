// Administration → Nouveautés (/admin/nouveautes) : ce que les utilisateurs lisent dans « Quoi de neuf » (site,
// app ou les deux). Une nouveauté est un brouillon tant qu'elle n'est pas publiée ; publiée avec une date future,
// elle apparaît à cette date. Outils selon le nombre : pastilles d'état à partir de 6, recherche à partir de 15.
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { createAdminNews, deleteAdminNews, getAdminNews, updateAdminNews, type AdminNews, type NewsFields } from '../../api/admin'
import { SearchBox } from '../../components/list'
import { Empty, Icon, Msg, Seg, Sheet, Skeleton } from '../../components/ui'
import { confirmDialog } from '../../components/confirm'
import { locale, t } from '../../i18n'
import { NewsBody } from '../WhatsNew'
import { useSaved } from '../settings/shared'
import { AdminHead, BackToAdmin, errorText, useAdmin } from './shared'

type State = AdminNews['state']
type Platform = AdminNews['platform']
const STATE_LABEL: Record<State, string> = { draft: 'Brouillon', scheduled: 'Programmée', published: 'Publiée' }
const FILTER_LABEL: Record<State, string> = { draft: 'Brouillons', scheduled: 'Programmées', published: 'Publiées' }
const PLATFORM_LABEL: Record<Platform, string> = { all: 'Site et app', web: 'Site', app: 'App' }
const FILTER_FROM = 6
const SEARCH_FROM = 15
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
/** ISO → valeur d'un champ datetime-local (heure locale), et retour. */
const localInput = (iso: string) => {
  const d = new Date(iso)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
const fromLocalInput = (v: string) => new Date(v).toISOString()

function Editor({ item, onClose, onSaved }: { item: AdminNews | null; onClose: () => void; onSaved: (n: AdminNews | null, id?: number) => void }) {
  const run = useAdmin()
  const [f, setF] = useState({
    title: item?.title || '', body: item?.body || '', title_en: item?.title_en || '', body_en: item?.body_en || '',
    // Brouillon daté du passé (sa création) : publié maintenant, il prend la date du jour (l'API fait de même).
    platform: (item?.platform || 'all') as Platform,
    date: localInput(item && (item.published || new Date(item.date).getTime() > Date.now()) ? item.date : new Date().toISOString()),
  })
  const [english, setEnglish] = useState(!!(item?.title_en || item?.body_en))
  const [preview, setPreview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const save = async (published: boolean) => {
    setBusy(true); setErr('')
    const fields: NewsFields = { ...f, title_en: f.title_en || null, body_en: f.body_en || null, date: fromLocalInput(f.date), published }
    try { onSaved(await run(() => item ? updateAdminNews(item.id, fields) : createAdminNews(fields))) }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); save(true) }
  const remove = async () => {
    if (!item || !await confirmDialog({ message: t('Supprimer cette nouveauté ?'), confirmLabel: t('Supprimer'), danger: true })) return
    setBusy(true)
    try { await run(() => deleteAdminNews(item.id)); onSaved(null, item.id) } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  const future = new Date(f.date).getTime() > Date.now() + 60000
  const ready = f.title.trim() && f.body.trim()
  return (
    <Sheet title={item ? t('Modifier la nouveauté') : t('Ajouter une nouveauté')} onClose={onClose} labelledBy="news-edit-title">
      <form className="col" style={{ gap: 14 }} onSubmit={submit}>
        {err && <Msg kind="err">{err}</Msg>}
        <label className="field">{t('Titre')}<input className="input" value={f.title} maxLength={160} onChange={e => setF({ ...f, title: e.target.value })} required autoFocus /></label>
        <div className="field">
          <div className="field-row"><span>{t('Texte')}</span>
            <button type="button" className="linkbtn small" onClick={() => setPreview(p => !p)}>{preview ? t('Modifier') : t('Aperçu')}</button></div>
          {preview ? <div className="card news-card" style={{ fontWeight: 400 }}><NewsBody text={f.body} /></div>
            : <textarea className="input textarea" value={f.body} maxLength={4000} onChange={e => setF({ ...f, body: e.target.value })} required />}
          <span className="field-hint">{t('Ce que la personne peut faire maintenant, en deux ou trois phrases. **gras**, - liste et [lien](/partage) possibles.')}</span>
        </div>
        <div className="field"><span>{t('Pour')}</span>
          <Seg<Platform> label={t('Pour')} value={f.platform} onChange={platform => setF({ ...f, platform })}
                         options={(Object.keys(PLATFORM_LABEL) as Platform[]).map(p => [p, t(PLATFORM_LABEL[p])])} />
        </div>
        <label className="field">{t('Date')}
          <input className="input" type="datetime-local" value={f.date} onChange={e => setF({ ...f, date: e.target.value })} required style={{ maxWidth: 260 }} />
          <span className="field-hint">{future ? t('Date future : la nouveauté apparaîtra à cette date.') : t('Affichée avec la nouveauté ; les plus récentes passent en premier.')}</span>
        </label>
        {english ? <>
          <label className="field">{t('Titre en anglais')}<input className="input" value={f.title_en} maxLength={160} onChange={e => setF({ ...f, title_en: e.target.value })} /></label>
          <label className="field">{t('Texte en anglais')}<textarea className="input textarea" value={f.body_en} maxLength={4000} onChange={e => setF({ ...f, body_en: e.target.value })} />
            <span className="field-hint">{t('Vide : les utilisateurs en anglais lisent le français.')}</span></label>
        </> : <button type="button" className="linkbtn small" style={{ alignSelf: 'flex-start' }} onClick={() => setEnglish(true)}>{t('Ajouter une version anglaise')}</button>}
        <div className="row admin-actions">
          <button className="btn btn-primary" disabled={busy || !ready}>{item?.published ? t('Enregistrer') : future ? t('Programmer') : t('Publier')}</button>
          {!item?.published && <button type="button" className="btn" disabled={busy || !ready} onClick={() => save(false)}>{t('Enregistrer le brouillon')}</button>}
          {item?.published && <button type="button" className="btn" disabled={busy} onClick={() => save(false)}>{t('Repasser en brouillon')}</button>}
          {item && <button type="button" className="btn btn-ghost btn-danger" disabled={busy} onClick={remove}><Icon name="trash" size={16} />{t('Supprimer')}</button>}
        </div>
      </form>
    </Sheet>
  )
}

export default function AdminNewsPage() {
  const run = useAdmin()
  const [items, setItems] = useState<AdminNews[] | null>(null)
  const [err, setErr] = useState('')
  const [editing, setEditing] = useState<AdminNews | 'new' | null>(null)
  const [state, setState] = useState<State | ''>('')
  const [q, setQ] = useState('')
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminNews).then(setItems).catch(e => setErr(errorText(e))) }, [run])
  const counts = useMemo(() => {
    const c: Record<State, number> = { draft: 0, scheduled: 0, published: 0 }
    for (const x of items || []) c[x.state]++
    return c
  }, [items])
  const needle = q.trim().toLowerCase()
  const shown = (items || []).filter(x => (!state || x.state === state) && (!needle || `${x.title} ${x.body}`.toLowerCase().includes(needle)))
  const onSaved = (n: AdminNews | null, removed?: number) => {
    setEditing(null)
    ok()
    setItems(list => {
      const rest = (list || []).filter(x => x.id !== (n?.id ?? removed))
      return n ? [...rest, n].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id) : rest
    })
  }
  const total = items?.length ?? 0
  return (
    <>
      <BackToAdmin />
      <AdminHead title={t('Nouveautés')} action={items && total > 0 && (
        <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}><Icon name="plus" />{t('Ajouter une nouveauté')}</button>
      )}>{t('Ce que les utilisateurs lisent dans « Quoi de neuf », sur le site et dans l’app.')}</AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <Skeleton h={72} n={3} />}
      {items && total === 0 && (
        <Empty title={t('Aucune nouveauté')} icon="star">
          <p style={{ margin: '0 0 12px' }}>{t('Annoncez ce qui change pour les utilisateurs : ils le verront dans « Quoi de neuf », avec une pastille tant qu’ils ne l’ont pas lu.')}</p>
          <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}><Icon name="plus" />{t('Ajouter une nouveauté')}</button>
        </Empty>
      )}
      {total >= SEARCH_FROM && <SearchBox value={q} onChange={setQ} label={t('Chercher une nouveauté')} placeholder={t('Chercher une nouveauté')} />}
      {total >= FILTER_FROM && (
        <div className="chips" role="group" aria-label={t('Filtrer par état')}>
          <button type="button" className="chip" aria-pressed={!state} onClick={() => setState('')}>{t('Toutes')} <span className="fchip-n">{total}</span></button>
          {(Object.keys(STATE_LABEL) as State[]).filter(s => counts[s]).map(s => (
            <button key={s} type="button" className="chip" aria-pressed={state === s} onClick={() => setState(state === s ? '' : s)}>
              {t(FILTER_LABEL[s])} <span className="fchip-n">{counts[s]}</span>
            </button>
          ))}
        </div>
      )}
      {items && total > 0 && (
        <div className="card card-flush set-list admin-news">
          {shown.map(x => (
            <button key={x.id} type="button" className="set-row" onClick={() => setEditing(x)}>
              <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
                <span className="strong ellipsis">{x.title}</span>
                <span className="tiny muted">{day(x.date)} · {t(PLATFORM_LABEL[x.platform])}</span>
              </span>
              <span className={`status status-${x.state === 'published' ? 'ok' : x.state === 'scheduled' ? 'warn' : 'muted'}`}>{t(STATE_LABEL[x.state])}</span>
              <Icon name="right" size={16} />
            </button>
          ))}
          {!shown.length && <p className="small muted" style={{ padding: '12px 16px', margin: 0 }}>{t('Aucune nouveauté ne correspond.')}</p>}
        </div>
      )}
      {editing && <Editor item={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={onSaved} />}
      {saved}
    </>
  )
}
