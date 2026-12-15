// Administration → Vision (/admin/vision, user story 62) : la feuille de route des réseaux que cm va ajouter, telle
// qu'elle paraît sur la page publique /vision. Édition en place : ajouter (au rang voulu), modifier (textes publics en
// français et en anglais, champs internes : effort, user story, note), réordonner (boutons monter/descendre, ou glisser
// une ligne sur une autre), afficher ou masquer au public, supprimer après confirmation. Chaque changement est
// enregistré tout de suite. API : /api/cm/admin/vision (api/src/cm/apps/admin/vision/router.py).
import { useCallback, useEffect, useMemo, useState, type DragEvent, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { createAdminVision, deleteAdminVision, getAdminVision, orderAdminVision, updateAdminVision, type VisionFields } from '../api'
import { confirmDialog } from '../../../ui/confirm'
import { Empty, Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { VISION_STATUTS, VISION_STATUT_LABEL, deplacer, type LigneVisionAdmin, type VisionStatut } from '../../../core/apps/accueil/landing/vision.ts'
import { fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useSaved } from '../../espace/settings'
import '../../../ui/notifications.css'
import { AdminHead, Pill, errorText, useAdmin } from '../shared'
import { STORY_STATUS_TONE } from '../stories'

/** Champs du formulaire (textes vides = rien). */
interface Form {
  network: string; network_en: string; detail: string; detail_en: string; status: VisionStatut
  audience: string; audience_en: string; competitors: string; competitors_en: string; api_access: string; api_access_en: string
  effort: string; story_ref: string; note: string; public: boolean; position: string
}
const TEXTES_EN = ['network', 'detail', 'audience', 'competitors', 'api_access'] as const

const vide = (n: number): Form => ({
  network: '', network_en: '', detail: '', detail_en: '', status: 'idea', audience: '', audience_en: '', competitors: '',
  competitors_en: '', api_access: '', api_access_en: '', effort: '', story_ref: '', note: '', public: true, position: String(n + 1),
})
const depuis = (r: LigneVisionAdmin): Form => ({
  network: r.network, network_en: r.network_en || '', detail: r.detail || '', detail_en: r.detail_en || '', status: r.status,
  audience: r.audience || '', audience_en: r.audience_en || '', competitors: r.competitors || '', competitors_en: r.competitors_en || '',
  api_access: r.api_access || '', api_access_en: r.api_access_en || '', effort: r.effort || '', story_ref: r.story_ref ? String(r.story_ref) : '',
  note: r.note || '', public: r.public, position: String(r.position),
})
const champs = (f: Form, creation: boolean): VisionFields => {
  const s = (v: string) => v.trim() || null
  const out: VisionFields = {
    network: f.network.trim(), network_en: s(f.network_en), detail: s(f.detail), detail_en: s(f.detail_en), status: f.status,
    audience: s(f.audience), audience_en: s(f.audience_en), competitors: s(f.competitors), competitors_en: s(f.competitors_en),
    api_access: s(f.api_access), api_access_en: s(f.api_access_en), effort: s(f.effort),
    story_ref: f.story_ref.trim() ? Number(f.story_ref) : null, note: s(f.note), public: f.public,
  }
  if (creation) out.position = Number(f.position)
  return out
}
/** Textes publics remplis en français mais pas en anglais. */
const enManquants = (r: LigneVisionAdmin) => TEXTES_EN.filter(c => r[c] && !r[`${c}_en`]).length

/** Formulaire d'une ligne, en place dans la liste (création : rang choisi, à la fin par défaut). */
function Editeur({ row, total, onSave, onCancel }: {
  row: LigneVisionAdmin | null; total: number; onSave: (f: VisionFields) => Promise<void>; onCancel: () => void
}) {
  const initial = useMemo(() => (row ? depuis(row) : vide(total)), [row, total])
  const [f, setF] = useState<Form>(initial)
  const [lang, setLang] = useState<'fr' | 'en'>('fr')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF(x => ({ ...x, [k]: v }))
  const story = f.story_ref.trim()
  const storyOk = !story || /^\d{1,6}$/.test(story)
  const ready = !!f.network.trim() && storyOk
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!ready || busy) return
    setBusy(true); setErr('')
    try { await onSave(champs(f, !row)) } catch (x) { setErr(errorText(x)); setBusy(false) }
  }
  const cancel = async () => {
    if (JSON.stringify(f) !== JSON.stringify(initial)
      && !await confirmDialog({ message: t('Quitter sans enregistrer ? Les modifications seront perdues.'), confirmLabel: t('Quitter'), danger: true })) return
    onCancel()
  }
  const id = row ? `avx-${row.id}` : 'avx-new'
  const en = lang === 'en'
  const texte = (k: typeof TEXTES_EN[number], label: string, max: number, required = false) => {
    const key = (en ? `${k}_en` : k) as keyof Form
    return (
      <label className="field">{en ? t('{champ} en anglais', { champ: label }) : label}
        <input className="input" value={f[key] as string} maxLength={max} required={required && !en} onChange={e => set(key, e.target.value)} />
      </label>
    )
  }
  return (
    <form className="avx-form" onSubmit={submit} aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`} className="adm-side-title">{row ? t('Modifier « {reseau} »', { reseau: row.network }) : t('Ajouter un réseau')}</h3>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="field-row">
        <span className="adm-side-title">{t('Sur la page publique')}</span>
        <Seg<'fr' | 'en'> label={t('Langue')} value={lang} onChange={setLang} options={[['fr', t('Français')], ['en', t('Anglais')]]} />
      </div>
      <div className="avx-grid">
        {texte('network', t('Réseau'), 120, true)}
        {texte('detail', t('Précision'), 300)}
        {texte('audience', t('Audience (ordre de grandeur)'), 200)}
        {texte('competitors', t('Chez les autres outils'), 300)}
        <div className="avx-wide">{texte('api_access', t('Accès à l’API'), 400)}</div>
      </div>
      {en && <span className="field-hint">{t('Vide : la page en anglais montre le français.')}</span>}
      <div className="avx-grid">
        <label className="field">{t('État')}
          <select className="input" value={f.status} onChange={e => set('status', e.target.value as VisionStatut)}>
            {VISION_STATUTS.map(s => <option key={s} value={s}>{t(VISION_STATUT_LABEL[s])}</option>)}
          </select>
        </label>
        {!row && (
          <label className="field">{t('Rang')}
            <select className="input" value={f.position} onChange={e => set('position', e.target.value)}>
              {Array.from({ length: total + 1 }, (_, i) => <option key={i} value={i + 1}>{i === total ? t('{n} (à la fin)', { n: i + 1 }) : String(i + 1)}</option>)}
            </select>
          </label>
        )}
        <label className="row-nw avx-public">
          <input type="checkbox" role="switch" className="nt-switch" checked={f.public} onChange={e => set('public', e.target.checked)} />
          <span className="small">{f.public ? t('Affiché sur la page publique') : t('Masqué au public')}</span>
        </label>
      </div>
      <span className="adm-side-title">{t('Interne (jamais affiché au public)')}</span>
      <div className="avx-grid">
        <label className="field">{t('Effort')}<input className="input" value={f.effort} maxLength={80} onChange={e => set('effort', e.target.value)} /></label>
        <label className="field">{t('User story n°')}
          <input className="input" inputMode="numeric" value={f.story_ref} maxLength={6} aria-invalid={!storyOk} onChange={e => set('story_ref', e.target.value)} />
          {!storyOk && <span className="field-hint">{t('Un numéro, sans lettres.')}</span>}
        </label>
        <label className="field avx-wide">{t('Note')}
          <textarea className="input textarea" rows={3} value={f.note} maxLength={4000} onChange={e => set('note', e.target.value)} />
        </label>
      </div>
      <div className="row-nw avx-form-btns">
        <button type="button" className="btn" disabled={busy} onClick={cancel}>{t('Annuler')}</button>
        <button className="btn btn-primary" disabled={busy || !ready}>{row ? t('Enregistrer') : t('Ajouter')}</button>
      </div>
    </form>
  )
}

export default function AdminVision() {
  const run = useAdmin()
  const [rows, setRows] = useState<LigneVisionAdmin[] | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [edit, setEdit] = useState<number | 'new' | null>(null)
  const [drag, setDrag] = useState<number | null>(null)
  const [over, setOver] = useState<number | null>(null)
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminVision).then(setRows).catch(e => setErr(errorText(e))) }, [run])

  /** Un appel qui change la liste : une seule à la fois, erreur affichée, « Enregistré ». */
  const act = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true); setErr('')
    try { await fn(); ok() } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }, [ok])
  const order = (ids: number[] | null) => { if (ids) act(async () => setRows(await run(() => orderAdminVision(ids)))) }
  const ids = (rows || []).map(r => r.id)
  const replace = (r: LigneVisionAdmin) => setRows(list => (list || []).map(x => (x.id === r.id ? r : x)))
  const togglePublic = (r: LigneVisionAdmin) => act(async () => replace(await run(() => updateAdminVision(r.id, { public: !r.public }))))
  const remove = async (r: LigneVisionAdmin) => {
    if (!await confirmDialog({ message: t('Supprimer « {reseau} » de la feuille de route ? Pour seulement le cacher, masquez-le au public.', { reseau: r.network }), confirmLabel: t('Supprimer'), danger: true })) return
    act(async () => { await run(() => deleteAdminVision(r.id)); setRows(await run(getAdminVision)); if (edit === r.id) setEdit(null) })
  }
  const saveRow = async (r: LigneVisionAdmin, f: VisionFields) => { replace(await run(() => updateAdminVision(r.id, f))); setEdit(null); ok() }
  const create = async (f: VisionFields) => { await run(() => createAdminVision(f)); setRows(await run(getAdminVision)); setEdit(null); ok() }

  // Glisser une ligne sur une autre : elle prend sa place.
  const onDrop = (e: DragEvent, target: number) => {
    e.preventDefault()
    if (drag != null) order(deplacer(ids, drag, { vers: ids.indexOf(target) }))
    setDrag(null); setOver(null)
  }

  const total = rows?.length ?? 0
  const shown = (rows || []).filter(r => r.public).length
  return (
    <>
      <AdminHead title={t('Notre vision')} action={
        <div className="row" style={{ gap: 8 }}>
          <Link to="/vision" className="btn btn-sm" target="_blank" rel="noopener">{t('Voir la page publique')}</Link>
          {rows && edit !== 'new' && <button type="button" className="btn btn-sm btn-primary" onClick={() => setEdit('new')}><Icon name="plus" size={16} />{t('Ajouter un réseau')}</button>}
        </div>
      }>
        {t('Les réseaux que cm va ajouter, par ordre de priorité. Les lignes affichées au public forment la page /vision, sans les champs internes (effort, user story, note).')}
      </AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!rows && !err && <Skeleton h={72} n={5} />}
      {edit === 'new' && rows && (
        <section className="card"><Editeur row={null} total={total} onSave={create} onCancel={() => setEdit(null)} /></section>
      )}
      {rows && total === 0 && edit !== 'new' && (
        <Empty title={t('Feuille de route vide')} icon="list">
          <button type="button" className="btn btn-primary" onClick={() => setEdit('new')}><Icon name="plus" />{t('Ajouter un réseau')}</button>
        </Empty>
      )}
      {rows && total > 0 && (
        <section className="card card-flush" aria-labelledby="avx-head">
          <h2 id="avx-head" className="adm-cat-head">{t('Par ordre de priorité')}<span className="adm-count" title={t('Affichées au public')}>{shown}/{total}</span></h2>
          <p className="tiny muted avx-tip only-desktop">{t('Glissez une ligne sur une autre pour la déplacer, ou utilisez les flèches.')}</p>
          <ol className="avx-list">
            {rows.map((r, i) => {
              const manque = enManquants(r)
              if (edit === r.id) return <li key={r.id} className="avx-row avx-editing"><Editeur row={r} total={total} onSave={f => saveRow(r, f)} onCancel={() => setEdit(null)} /></li>
              return (
                <li key={r.id} className={`avx-row${r.public ? '' : ' avx-hidden'}${over === r.id && drag !== r.id ? ' avx-over' : ''}${drag === r.id ? ' avx-dragging' : ''}`}
                    draggable={!busy && edit == null}
                    onDragStart={e => { setDrag(r.id); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(r.id)) }}
                    onDragEnd={() => { setDrag(null); setOver(null) }}
                    onDragOver={e => { if (drag != null) { e.preventDefault(); setOver(r.id) } }}
                    onDrop={e => onDrop(e, r.id)}>
                  <span className="avx-rank" aria-label={t('Rang {n}', { n: r.position })}>{r.position}</span>
                  <div className="avx-main">
                    <span className="row-nw avx-title">
                      <span className="strong">{r.network}</span>
                      <Pill tone={STORY_STATUS_TONE[r.status]} dot>{t(VISION_STATUT_LABEL[r.status])}</Pill>
                      {!r.public && <Pill tone="muted">{t('Masqué au public')}</Pill>}
                    </span>
                    {r.detail && <span className="small muted">{r.detail}</span>}
                    <span className="tiny muted avx-meta">
                      {r.effort && <span>{t('Effort : {effort}', { effort: r.effort })}</span>}
                      {r.story_ref && <Link to={`/admin/user-stories/${r.story_ref}`}>{t('User story {n}', { n: r.story_ref })}</Link>}
                      {manque > 0 && <span>{manque > 1 ? t('{n} textes sans anglais', { n: manque }) : t('1 texte sans anglais')}</span>}
                      {r.updated_at && <span>{t('Modifié le {date}', { date: fmtDateTime(r.updated_at) })}{r.updated_by?.name ? ` · ${r.updated_by.name}` : ''}</span>}
                    </span>
                    {r.note && <span className="small avx-note">{r.note}</span>}
                  </div>
                  <div className="avx-actions">
                    <label className="row-nw avx-public" title={r.public ? t('Affiché sur la page publique') : t('Masqué au public')}>
                      <input type="checkbox" role="switch" className="nt-switch" checked={r.public} disabled={busy}
                             aria-label={t('« {reseau} » sur la page publique', { reseau: r.network })} onChange={() => togglePublic(r)} />
                      <span className="tiny muted">{t('Public')}</span>
                    </label>
                    <span className="row-nw" style={{ gap: 2 }}>
                      <button type="button" className="btn btn-ghost btn-sm icon-btn" disabled={busy || i === 0} onClick={() => order(deplacer(ids, r.id, { delta: -1 }))}
                              aria-label={t('Monter « {reseau} »', { reseau: r.network })} title={t('Monter')}><Icon name="up" size={16} /></button>
                      <button type="button" className="btn btn-ghost btn-sm icon-btn" disabled={busy || i === total - 1} onClick={() => order(deplacer(ids, r.id, { delta: 1 }))}
                              aria-label={t('Descendre « {reseau} »', { reseau: r.network })} title={t('Descendre')}><Icon name="down" size={16} /></button>
                      <button type="button" className="btn btn-ghost btn-sm icon-btn" disabled={busy || edit != null} onClick={() => setEdit(r.id)}
                              aria-label={t('Modifier « {reseau} »', { reseau: r.network })} title={t('Modifier')}><Icon name="edit" size={16} /></button>
                      <button type="button" className="btn btn-ghost btn-danger btn-sm icon-btn" disabled={busy} onClick={() => remove(r)}
                              aria-label={t('Supprimer « {reseau} »', { reseau: r.network })} title={t('Supprimer')}><Icon name="trash" size={16} /></button>
                    </span>
                  </div>
                </li>
              )
            })}
          </ol>
        </section>
      )}
      {saved}
    </>
  )
}
