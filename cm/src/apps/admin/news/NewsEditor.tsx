import { useCallback, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import type { NewsFile } from '../../../core/socle/news.ts'
import { type AdminNews } from '../../../lib/admin-public-api'
import { useNow } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Seg } from '../../../ui/ui'
import { createAdminNews, deleteAdminNews, updateAdminNews } from '../api'
import { BackTo, Pill, errorText, useAdmin, useSaveShortcut } from '../shared'
import { Blocks } from './Blocks'
import { fieldsOf, filesOf, formOf, problemOf, type NewsForm } from './draft'
import { LIST, PLATFORM_LABEL, STATE_LABEL, STATE_TONE, type Platform } from './labels'
import { MediaSlots, UploadCount, type Lang } from './MediaSlots'
import { Preview } from './Preview'
import { Swatches } from './Swatches'

export function NewsEditor({ item, onSaved }: { item: AdminNews | null; onSaved: (n: AdminNews | null, id?: number) => void }) {
  const now = useNow(30_000)
  const run = useAdmin()
  const nav = useNavigate()
  const [initial] = useState(() => formOf(item))
  const [f, setF] = useState(initial)
  const [files, setFiles] = useState(() => filesOf(item?.files ?? []))
  const [lang, setLang] = useState<Lang>('fr')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [uploads, setUploads] = useState(0)
  const countUpload = useCallback((delta: 1 | -1) => setUploads(n => n + delta), [])
  const dirty = useMemo(() => JSON.stringify(f) !== JSON.stringify(initial), [f, initial])
  const problem = uploads ? 'Un fichier est en cours d’envoi.' : problemOf(f)
  const set = (patch: Partial<NewsForm>) => setF(old => ({ ...old, ...patch }))
  const addFile = (file: NewsFile) => setFiles(old => ({ ...old, [file.id]: file }))
  const updateBlocks = (fn: (list: NewsForm['blocks']) => NewsForm['blocks']) => setF(old => ({ ...old, blocks: fn(old.blocks) }))
  const save = useCallback(async (published: boolean) => {
    if (busy) return
    if (problem) { setErr(t(problem)); return }
    setBusy(true); setErr('')
    const fields = fieldsOf(f, files, published)
    try { onSaved(await run(() => item ? updateAdminNews(item.id, fields) : createAdminNews(fields))) }
    catch (e) { setErr(errorText(e)); setBusy(false) }
  }, [f, files, problem, busy, item, run, onSaved])
  // Ctrl+S garde l'état actuel : brouillon reste brouillon, publiée reste publiée.
  useSaveShortcut(() => save(!!item?.published))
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
  return (
    // Entrée dans un champ ne publie pas : seul le bouton le fait.
    <UploadCount.Provider value={countUpload}><form className="adm-page" onSubmit={e => e.preventDefault()}>
      <BackTo to={LIST} label={t('Nouveautés')} />
      <div className="adm-page-head">
        <h1 className="adm-edit-title">{item ? t('Modifier la nouveauté') : t('Ajouter une nouveauté')}</h1>
        {item && <Pill tone={STATE_TONE[item.state]} dot>{t(STATE_LABEL[item.state])}</Pill>}
        <span className="grow" />
        <Seg<Lang> label={t('Langue')} value={lang} onChange={setLang} options={[['fr', t('Français')], ['en', t('Anglais')]]} />
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-editor adm-editor-news">
        <div className="adm-editor-main">
          <section className="card col adm-form-card">
            <span className="adm-side-title">{t('En-tête')}</span>
            <label className="field">{en ? t('Titre en anglais') : t('Titre')}
              <input className="input" value={en ? f.title_en : f.title} maxLength={160} onChange={e => set(en ? { title_en: e.target.value } : { title: e.target.value })} />
              {en && <span className="field-hint">{t('Vide : les utilisateurs en anglais lisent le français.')}</span>}</label>
            <div className="field"><span>{t('Couleur du titre')}</span><Swatches label={t('Couleur du titre')} value={f.accent} onPick={accent => set({ accent })} /></div>
            <label className="field">{en ? t('Introduction en anglais') : t('Introduction')}
              <textarea className="input textarea" rows={3} value={en ? f.lead_en : f.lead} maxLength={300} onChange={e => set(en ? { lead_en: e.target.value } : { lead: e.target.value })} />
              {!en && <span className="field-hint">{t('Une ou deux phrases, lues aussi dans la liste et la fenêtre de rappel.')}</span>}</label>
            <div className="field"><span>{t('Couverture')}</span>
              <MediaSlots slots={f.cover} lang={lang} files={files} onChange={(slot, file) => {
                if (file) addFile(file)
                setF(old => ({ ...old, cover: { ...old.cover, [slot]: file?.id ?? null } }))
              }} /></div>
          </section>
          <section className="card col adm-form-card">
            <span className="adm-side-title">{t('Contenu')}</span>
            <Blocks blocks={f.blocks} lang={lang} files={files} update={updateBlocks} addFile={addFile} />
          </section>
          <section className="card col adm-form-card">
            <span className="adm-side-title">{t('Diffusion')}</span>
            <div className="field"><span>{t('Pour')}</span>
              <Seg<Platform> label={t('Pour')} value={f.platform} onChange={platform => set({ platform })}
                             options={(Object.keys(PLATFORM_LABEL) as Platform[]).map(p => [p, t(PLATFORM_LABEL[p])])} />
            </div>
            <label className="field">{t('Date')}
              <input className="input" type="datetime-local" value={f.date} onChange={e => { if (e.target.value) set({ date: e.target.value }) }} required style={{ maxWidth: 280 }} />
              <span className="field-hint">{future ? t('Date future : la nouveauté apparaîtra à cette date.') : t('Affichée avec la nouveauté ; les plus récentes passent en premier.')}</span>
            </label>
          </section>
        </div>
        <aside className="adm-editor-side"><Preview form={f} lang={lang} files={files} /></aside>
      </div>
      <div className="actionbar adm-actionbar">
        <span className="small muted only-desktop">{problem ? t(problem) : dirty ? t('Modifications non enregistrées') : future ? t('Programmée : visible à la date choisie.') : t('Ctrl+S pour enregistrer')}</span>
        <div className="row-nw adm-actionbar-btns">
          {item && <button type="button" className="btn btn-ghost btn-danger icon-btn" disabled={busy} onClick={remove} aria-label={t('Supprimer')} title={t('Supprimer')}><Icon name="trash" /></button>}
          {!item && <button type="button" className="btn only-desktop" disabled={busy} onClick={cancel}>{t('Annuler')}</button>}
          {!item?.published && <button type="button" className="btn" disabled={busy} onClick={() => save(false)}><span className="only-desktop">{t('Enregistrer le brouillon')}</span><span className="only-mobile">{t('Brouillon')}</span></button>}
          {item?.published && <button type="button" className="btn" disabled={busy} onClick={() => save(false)}><span className="only-desktop">{t('Repasser en brouillon')}</span><span className="only-mobile">{t('Brouillon')}</span></button>}
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => save(true)}>{item?.published ? t('Enregistrer') : future ? t('Programmer') : t('Publier')}</button>
        </div>
      </div>
    </form></UploadCount.Provider>
  )
}
