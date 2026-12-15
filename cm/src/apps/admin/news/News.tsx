// Administration → Nouveautés (/admin/nouveautes) : ce que les utilisateurs lisent dans « Quoi de neuf » (site,
// app ou les deux). Une nouveauté est un brouillon tant qu'elle n'est pas publiée ; publiée avec une date future,
// elle apparaît à cette date. Rédaction en pleine page (/admin/nouveautes/nouvelle, /admin/nouveautes/:id) avec
// l'aperçu tel que le lira l'utilisateur. Pastilles d'état à partir de 2 nouveautés, recherche à partir de 8.
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { type AdminNews, type NewsFields } from '../../../lib/admin-public-api'
import { createAdminNews, deleteAdminNews, getAdminNews, updateAdminNews } from '../api'
import { SearchBox } from '../../../ui/list'
import { Empty, Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { locale, t } from '../../../lib/i18n'
import { NewsBody } from '../../espace/news'
import { useSaved } from '../../espace/settings'
import { useNow } from '../../../lib/hooks'
import { AdminHead, BackTo, Pill, errorText, useAdmin, useSaveShortcut, type Tone } from '../shared'

type State = AdminNews['state']
type Platform = AdminNews['platform']
const LIST = '/admin/nouveautes'
const STATES: State[] = ['draft', 'scheduled', 'published']
const STATE_LABEL: Record<State, string> = { draft: 'Brouillon', scheduled: 'Programmée', published: 'Publiée' }
const STATE_TONE: Record<State, Tone> = { draft: 'muted', scheduled: 'info', published: 'ok' }
const FILTER_LABEL: Record<State, string> = { draft: 'Brouillons', scheduled: 'Programmées', published: 'Publiées' }
const PLATFORM_LABEL: Record<Platform, string> = { all: 'Site et app', web: 'Site', app: 'App' }
const FILTER_FROM = 2
const SEARCH_FROM = 8
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
/** ISO → valeur d'un champ datetime-local (heure locale), et retour. */
const localInput = (iso: string) => {
  const d = new Date(iso)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
const fromLocalInput = (v: string) => new Date(v).toISOString()
/** Texte d'aperçu d'une ligne : le Markdown sans ses signes. */
const plain = (md: string) => md.replaceAll(/[#*_`>]+/g, '').replaceAll(/\[([^\]]*)\]\([^)]*\)/g, '$1').replaceAll(/^\s*-\s+/gm, '').replaceAll(/\s+/g, ' ').trim()

function Editor({ item, onSaved }: { item: AdminNews | null; onSaved: (n: AdminNews | null, id?: number) => void }) {
  const now = useNow(30_000)
  const run = useAdmin()
  const nav = useNavigate()
  const [initial] = useState(() => ({
    title: item?.title || '', body: item?.body || '', title_en: item?.title_en || '', body_en: item?.body_en || '',
    platform: (item?.platform || 'all') as Platform,
    // Brouillon daté du passé (sa création) : publié maintenant, il prend la date du jour (l'API fait de même).
    date: localInput(item && (item.published || new Date(item.date).getTime() > Date.now()) ? item.date : new Date().toISOString()),
  }))
  const [f, setF] = useState(initial)
  const [lang, setLang] = useState<'fr' | 'en'>('fr')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const dirty = JSON.stringify(f) !== JSON.stringify(initial)
  const ready = !!(f.title.trim() && f.body.trim())
  const save = useCallback(async (published: boolean) => {
    if (!ready || busy) return
    setBusy(true); setErr('')
    const fields: NewsFields = { ...f, title_en: f.title_en || null, body_en: f.body_en || null, date: fromLocalInput(f.date), published }
    try { onSaved(await run(() => item ? updateAdminNews(item.id, fields) : createAdminNews(fields))) }
    catch (e) { setErr(errorText(e)); setBusy(false) }
  }, [f, ready, busy, item, run, onSaved])
  // Ctrl+S garde l'état actuel : brouillon reste brouillon, publiée reste publiée.
  useSaveShortcut(() => save(!!item?.published))
  const submit = (e: FormEvent) => { e.preventDefault(); save(true) }
  const remove = async () => {
    if (!item || !await confirmDialog({ message: t('Supprimer cette nouveauté ?'), confirmLabel: t('Supprimer'), danger: true })) return
    setBusy(true)
    try { await run(() => deleteAdminNews(item.id)); onSaved(null, item.id) } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  const cancel = async () => {
    if (dirty && !await confirmDialog({ message: t('Quitter sans enregistrer ? Les modifications seront perdues.'), confirmLabel: t('Quitter'), danger: true })) return
    nav(LIST)
  }
  const future = new Date(f.date).getTime() > now + 60000
  const en = lang === 'en'
  const pTitle = (en && f.title_en.trim()) || f.title
  const pBody = (en && f.body_en.trim()) || f.body
  return (
    <form className="adm-page" onSubmit={submit}>
      <BackTo to={LIST} label={t('Nouveautés')} />
      <div className="adm-page-head">
        <h1 className="adm-edit-title">{item ? t('Modifier la nouveauté') : t('Ajouter une nouveauté')}</h1>
        {item && <Pill tone={STATE_TONE[item.state]} dot>{t(STATE_LABEL[item.state])}</Pill>}
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-editor adm-editor-wide">
        <div className="adm-editor-main">
          <section className="card col adm-form-card">
            <div className="field-row">
              <span className="adm-side-title">{t('Contenu')}</span>
              <Seg<'fr' | 'en'> label={t('Langue')} value={lang} onChange={setLang} options={[['fr', t('Français')], ['en', t('Anglais')]]} />
            </div>
            {en ? <>
              <label className="field">{t('Titre en anglais')}<input className="input" value={f.title_en} maxLength={160} onChange={e => setF({ ...f, title_en: e.target.value })} /></label>
              <label className="field">{t('Texte en anglais')}<textarea className="input textarea adm-body" value={f.body_en} maxLength={4000} onChange={e => setF({ ...f, body_en: e.target.value })} />
                <span className="field-hint">{t('Vide : les utilisateurs en anglais lisent le français.')}</span></label>
            </> : <>
              <label className="field">{t('Titre')}<input className="input" value={f.title} maxLength={160} onChange={e => setF({ ...f, title: e.target.value })} required autoFocus={!item} /></label>
              <label className="field">{t('Texte')}<textarea className="input textarea adm-body" value={f.body} maxLength={4000} onChange={e => setF({ ...f, body: e.target.value })} required />
                <span className="field-hint">{t('Ce que la personne peut faire maintenant, en deux ou trois phrases. **gras**, - liste et [lien](/partage) possibles.')}</span></label>
            </>}
          </section>
          <section className="card col adm-form-card">
            <span className="adm-side-title">{t('Diffusion')}</span>
            <div className="field"><span>{t('Pour')}</span>
              <Seg<Platform> label={t('Pour')} value={f.platform} onChange={platform => setF({ ...f, platform })}
                             options={(Object.keys(PLATFORM_LABEL) as Platform[]).map(p => [p, t(PLATFORM_LABEL[p])])} />
            </div>
            <label className="field">{t('Date')}
              <input className="input" type="datetime-local" value={f.date} onChange={e => setF({ ...f, date: e.target.value })} required style={{ maxWidth: 280 }} />
              <span className="field-hint">{future ? t('Date future : la nouveauté apparaîtra à cette date.') : t('Affichée avec la nouveauté ; les plus récentes passent en premier.')}</span>
            </label>
          </section>
        </div>
        <aside className="adm-editor-side adm-sticky">
          <section className="col adm-preview-pane" aria-labelledby="news-prev">
            <h2 id="news-prev" className="adm-side-title"><Icon name="eye" size={15} />{t('Aperçu dans « Quoi de neuf »')}</h2>
            <article className="card col news-card adm-news-preview">
              <span className="row-nw" style={{ gap: 8 }}>
                <span className="news-new">{t('Nouveau')}</span>
                <span className="tiny muted">{day(fromLocalInput(f.date))} · {t(PLATFORM_LABEL[f.platform])}</span>
              </span>
              <h2>{pTitle || <span className="faint">{t('Titre de la nouveauté')}</span>}</h2>
              {pBody.trim() ? <div className="news-body"><NewsBody text={pBody} /></div> : <p className="faint">{t('Le texte apparaîtra ici.')}</p>}
            </article>
          </section>
        </aside>
      </div>
      <div className="actionbar adm-actionbar">
        <span className="small muted only-desktop">{dirty ? t('Modifications non enregistrées') : future ? t('Programmée : visible à la date choisie.') : t('Ctrl+S pour enregistrer')}</span>
        <div className="row-nw adm-actionbar-btns">
          {item && <button type="button" className="btn btn-ghost btn-danger icon-btn" disabled={busy} onClick={remove} aria-label={t('Supprimer')} title={t('Supprimer')}><Icon name="trash" /></button>}
          {!item && <button type="button" className="btn only-desktop" disabled={busy} onClick={cancel}>{t('Annuler')}</button>}
          {!item?.published && <button type="button" className="btn" disabled={busy || !ready} onClick={() => save(false)}><span className="only-desktop">{t('Enregistrer le brouillon')}</span><span className="only-mobile">{t('Brouillon')}</span></button>}
          {item?.published && <button type="button" className="btn" disabled={busy} onClick={() => save(false)}><span className="only-desktop">{t('Repasser en brouillon')}</span><span className="only-mobile">{t('Brouillon')}</span></button>}
          <button className="btn btn-primary" disabled={busy || !ready}>{item?.published ? t('Enregistrer') : future ? t('Programmer') : t('Publier')}</button>
        </div>
      </div>
    </form>
  )
}

export default function AdminNewsPage() {
  const run = useAdmin()
  const nav = useNavigate()
  const { id } = useParams()
  const [items, setItems] = useState<AdminNews[] | null>(null)
  const [err, setErr] = useState('')
  const [state, setState] = useState<State | ''>('')
  const [q, setQ] = useState('')
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminNews).then(setItems).catch(e => setErr(errorText(e))) }, [run])
  const counts = useMemo(() => {
    const c: Record<State, number> = { draft: 0, scheduled: 0, published: 0 }
    for (const x of items || []) c[x.state]++
    return c
  }, [items])
  const onSaved = useCallback((n: AdminNews | null, removed?: number) => {
    setItems(list => {
      const rest = (list || []).filter(x => x.id !== (n?.id ?? removed))
      return n ? [...rest, n].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id) : rest
    })
    ok()
    nav(LIST)
  }, [nav, ok])

  if (id) {
    const item = id === 'nouvelle' ? null : items?.find(x => String(x.id) === id)
    if (id !== 'nouvelle' && !items) return err ? <Msg kind="err">{err}</Msg> : <div className="adm-page"><Skeleton h={48} style={{ maxWidth: 320 }} /><Skeleton h={420} /></div>
    if (item === undefined) return <Empty title={t('Nouveauté introuvable')} icon="star"><Link to={LIST}>{t('Retour aux nouveautés')}</Link></Empty>
    return <Editor key={id} item={item} onSaved={onSaved} />
  }

  const needle = q.trim().toLowerCase()
  const shown = (items || []).filter(x => (!state || x.state === state) && (!needle || `${x.title} ${x.body}`.toLowerCase().includes(needle)))
  const total = items?.length ?? 0
  return (
    <>
      <AdminHead title={t('Nouveautés')} action={items && total > 0 && (
        <Link to={`${LIST}/nouvelle`} className="btn btn-primary"><Icon name="plus" />{t('Ajouter une nouveauté')}</Link>
      )}>{t('Ce que les utilisateurs lisent dans « Quoi de neuf », sur le site et dans l’app.')}</AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <Skeleton h={88} n={3} />}
      {items && total === 0 && (
        <Empty title={t('Aucune nouveauté')} icon="star">
          <p style={{ margin: '0 0 12px' }}>{t('Annoncez ce qui change pour les utilisateurs : ils le verront dans « Quoi de neuf », avec une pastille tant qu’ils ne l’ont pas lu.')}</p>
          <Link to={`${LIST}/nouvelle`} className="btn btn-primary"><Icon name="plus" />{t('Ajouter une nouveauté')}</Link>
        </Empty>
      )}
      {(total >= FILTER_FROM || total >= SEARCH_FROM) && (
        <div className="adm-toolbar">
          {total >= FILTER_FROM && (
            <div className="chips" role="group" aria-label={t('Filtrer par état')}>
              <button type="button" className="chip" aria-pressed={!state} onClick={() => setState('')}>{t('Toutes')} <span className="fchip-n">{total}</span></button>
              {STATES.filter(s => counts[s]).map(s => (
                <button key={s} type="button" className="chip" aria-pressed={state === s} onClick={() => setState(state === s ? '' : s)}>
                  {t(FILTER_LABEL[s])} <span className="fchip-n">{counts[s]}</span>
                </button>
              ))}
            </div>
          )}
          {total >= SEARCH_FROM && <div className="adm-toolbar-search"><SearchBox value={q} onChange={setQ} label={t('Chercher une nouveauté')} placeholder={t('Chercher une nouveauté')} /></div>}
        </div>
      )}
      {items && total > 0 && (
        <div className="adm-news-list">
          {shown.map(x => (
            <Link key={x.id} to={`${LIST}/${x.id}`} className={`card adm-news-item state-${x.state}`}>
              <span className="adm-news-date" aria-hidden="true">
                <b>{new Date(x.date).toLocaleDateString(locale(), { day: 'numeric' })}</b>
                <span>{new Date(x.date).toLocaleDateString(locale(), { month: 'short' })}</span>
              </span>
              <span className="adm-news-main">
                <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <Pill tone={STATE_TONE[x.state]} dot>{t(STATE_LABEL[x.state])}</Pill>
                  <span className="tiny muted">{day(x.date)} · {t(PLATFORM_LABEL[x.platform])}{x.title_en ? ' · FR + EN' : ''}</span>
                </span>
                <span className="adm-news-title">{x.title}</span>
                <span className="small muted clamp2">{plain(x.body)}</span>
              </span>
              <Icon name="right" size={16} />
            </Link>
          ))}
          {!shown.length && <p className="small muted">{t('Aucune nouveauté ne correspond.')}</p>}
        </div>
      )}
      {saved}
    </>
  )
}
