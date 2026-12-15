// Formulaire d'une émission de podcast : sa création connecte le compte de la plateforme Podcast (Mes réseaux →
// Connecter un compte → Podcast), sa modification règle l'émission depuis la fiche du compte (propriétaire seulement).
// Règles communes avec l'app et le serveur : core/apps/content/composer/podcast.ts ; appels : apps/espace/accounts/podcasts-api.ts.
import { useState } from 'react'
import { createShow, putShowImage, updateShow, type ShowInput } from './podcasts-api'
import { Icon, Msg, Sheet } from '../../../ui/ui'
import {
  APPLE_CATEGORIES, SHOW_PROBLEM_TEXT, SHOW_TYPE_LABEL, SHOW_TYPES, categoryLabel, imageSideOk, showProblems, slugify,
  type Category, type PodcastShow, type ShowType,
} from '../../../core/apps/content/composer/podcast.ts'
import { getLang, t } from '../../../lib/i18n'
import './podcasts.css'

/** Côté réel d'une image choisie (contrôle avant l'envoi : carré de 1 400 à 3 000 px). */
export function imageSide(file: File): Promise<{ w: number; h: number }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.addEventListener('load', () => { resolve({ w: img.naturalWidth, h: img.naturalHeight }); URL.revokeObjectURL(url) })
    img.addEventListener('error', () => { reject(new Error(t('Image illisible : JPEG ou PNG.'))); URL.revokeObjectURL(url) })
    img.src = url
  })
}

/** Langues proposées pour le flux (code de langue du flux, nom à traduire). */
const LANGS: [string, string][] = [['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien'], ['pt', 'Portugais']]

function CategoryPicker({ value, onChange }: { value: Category[]; onChange: (v: Category[]) => void }) {
  const lang = getLang()
  const rows = value.length ? value : [['', null] as unknown as Category]
  const set = (i: number, c: Category | null) => {
    const next = [...rows]
    if (c) next[i] = c; else next.splice(i, 1)
    onChange(next.filter(x => x[0]))
  }
  return (
    <fieldset className="pod-cats">
      <legend className="field">{t('Catégories Apple Podcasts (1 à 3)')}</legend>
      {rows.map((c, i) => (
        <div key={i} className="row" style={{ gap: 8 }}>
          <select className="input" aria-label={t('Catégorie {n}', { n: i + 1 })} value={c[0]} onChange={e => set(i, e.target.value ? [e.target.value, null] : null)}>
            <option value="">{t('Choisir…')}</option>
            {Object.keys(APPLE_CATEGORIES).map(m => <option key={m} value={m}>{categoryLabel([m, null], lang)}</option>)}
          </select>
          {c[0] && APPLE_CATEGORIES[c[0]]?.length > 0 && (
            <select className="input" aria-label={t('Sous-catégorie {n}', { n: i + 1 })} value={c[1] || ''} onChange={e => set(i, [c[0], e.target.value || null])}>
              <option value="">{t('(sans sous-catégorie)')}</option>
              {APPLE_CATEGORIES[c[0]].map(s => <option key={s} value={s}>{categoryLabel([c[0], s], lang).split(' › ')[1]}</option>)}
            </select>
          )}
          {value.length > 0 && <button type="button" className="icon-btn btn-sm btn-ghost" aria-label={t('Retirer')} onClick={() => set(i, null)}><Icon name="close" size={16} /></button>}
        </div>
      ))}
      {value.length > 0 && value.length < 3 && (
        <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => onChange([...value, ['', null] as unknown as Category])}>
          <Icon name="plus" size={16} />{t('Ajouter une catégorie')}
        </button>
      )}
    </fieldset>
  )
}

/** `show` null : nouvelle émission, créée dans mon propre espace (le serveur refuse un espace partagé). */
export function ShowForm({ show, onClose, onDone }: { show: PodcastShow | null; onClose: () => void; onDone: (s: PodcastShow) => void }) {
  const [f, setF] = useState<Required<Pick<ShowInput, 'title' | 'description' | 'author' | 'owner_email' | 'language'>> & ShowInput>(() => ({
    title: show?.title || '', subtitle: show?.subtitle || '', description: show?.description || '', author: show?.author || '',
    owner_name: show?.owner_name || '', owner_email: show?.owner_email || '', language: show?.language || 'fr',
    categories: show?.categories || [], explicit: show?.explicit || false, show_type: show?.show_type || 'episodic',
    website: show?.website || '', copyright: show?.copyright || '', locked: show ? show.locked : true, slug: show?.slug || '',
  }))
  const [slugTouched, setSlugTouched] = useState(!!show)
  const [image, setImage] = useState<File | null>(null)
  // Émission créée mais image refusée : un nouvel essai modifie celle-ci au lieu d'en créer une deuxième.
  const [made, setMade] = useState<PodcastShow | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF(x => ({
    ...x, [k]: v, ...(k === 'title' && !slugTouched ? { slug: slugify(String(v)) } : {}),
  }))
  const slugLocked = !!show && (show.published || 0) > 0
  const problems = showProblems({ ...f, categories: (f.categories || []).filter(c => c[0]), slug: f.slug || '' })
  const pickImage = async (file: File | null) => {
    setErr('')
    if (!file) { setImage(null); return }
    try {
      const { w, h } = await imageSide(file)
      if (!imageSideOk(w, h)) { setErr(t('Image : carré de 1 400 à 3 000 px (celle-ci fait {w} × {h}).', { w, h })); return }
      setImage(file)
    } catch (e) { setErr((e as Error).message) }
  }
  const save = async () => {
    if (problems.length) { setErr(t(SHOW_PROBLEM_TEXT[problems[0]])); return }
    if (!show && !image) { setErr(t('Ajoutez l’image de l’émission : Apple et Spotify la demandent.')); return }
    setBusy(true); setErr('')
    try {
      const body: ShowInput = { ...f, categories: (f.categories || []).filter(c => c[0]) }
      const current = show ?? made
      if (slugLocked || (current && body.slug === current.slug)) delete body.slug
      let saved = current ? await updateShow(current.id, body) : await createShow({ ...body, org_id: null })
      if (!show) setMade(saved)
      if (image) saved = await putShowImage(saved.id, image)
      onDone(saved)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={show ? t('Modifier l’émission') : t('Nouvelle émission')} onClose={onClose} className="pod-sheet">
      <form className="col" style={{ gap: 14 }} onSubmit={e => { e.preventDefault(); save() }}>
        {!show && <p className="small muted" style={{ margin: 0 }}>{t('Chapote sert le flux RSS de l’émission : vous l’inscrivez une fois sur Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube, puis chaque épisode programmé depuis Nouvelle publication y paraît à son heure.')}</p>}
        <label className="field">{t('Titre')}
          <input className="input" required maxLength={255} value={f.title} onChange={e => set('title', e.target.value)} />
        </label>
        <label className="field">{t('Sous-titre')} <span className="field-hint">{t('Facultatif : une phrase sous le titre.')}</span>
          <input className="input" maxLength={255} value={f.subtitle || ''} onChange={e => set('subtitle', e.target.value)} />
        </label>
        <label className="field">{t('Description')}
          <textarea className="input" required rows={4} maxLength={4000} value={f.description} onChange={e => set('description', e.target.value)} />
        </label>
        <div className="pod-grid2">
          <label className="field">{t('Auteur')}
            <input className="input" required maxLength={255} value={f.author} onChange={e => set('author', e.target.value)} />
          </label>
          <label className="field">{t('Langue')}
            <select className="input" value={f.language} onChange={e => set('language', e.target.value)}>
              {LANGS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
            </select>
          </label>
        </div>
        <div className="pod-grid2">
          <label className="field">{t('E-mail du propriétaire')}
            <span className="field-hint">{t('Une adresse dédiée à l’émission (ex. podcast@votre-domaine.fr), jamais une adresse personnelle : elle est publique dans le flux et reçoit les codes de vérification.')}</span>
            <input className="input" type="email" required placeholder="podcast@…" value={f.owner_email} onChange={e => set('owner_email', e.target.value)} />
          </label>
          <label className="field">{t('Nom du propriétaire')} <span className="field-hint">{t('Facultatif (sinon l’auteur).')}</span>
            <input className="input" maxLength={255} value={f.owner_name || ''} onChange={e => set('owner_name', e.target.value)} />
          </label>
        </div>
        <CategoryPicker value={f.categories || []} onChange={v => set('categories', v)} />
        <label className="field">{t('Type d’émission')}
          <select className="input" value={f.show_type} onChange={e => set('show_type', e.target.value as ShowType)}>
            {SHOW_TYPES.map(s => <option key={s} value={s}>{t(SHOW_TYPE_LABEL[s])}</option>)}
          </select>
        </label>
        <label className="field">{t('Image de l’émission')}
          <span className="field-hint">{t('Carré de 1 400 à 3 000 px, JPEG ou PNG (une image transparente est posée sur du blanc).')}</span>
          {show?.image_url && !image && <img className="pod-cover-sm" src={show.image_url} alt="" />}
          <input className="input" type="file" accept="image/jpeg,image/png" onChange={e => pickImage(e.target.files?.[0] || null)} />
        </label>
        <label className="field">{t('Adresse du flux')}
          <span className="field-hint">{slugLocked ? t('Fixée depuis la première publication : les plateformes suivent cette adresse.') : t('Lettres minuscules, chiffres et tirets. Ne la changez plus une fois le podcast inscrit.')}</span>
          <div className="pod-slug"><span className="muted">/podcast/</span>
            <input className="input" required disabled={slugLocked} value={f.slug} onChange={e => { setSlugTouched(true); set('slug', e.target.value.toLowerCase()) }} />
            <span className="muted">.xml</span></div>
        </label>
        <div className="pod-grid2">
          <label className="field">{t('Site')} <span className="field-hint">{t('Facultatif.')}</span>
            <input className="input" type="url" placeholder="https://" value={f.website || ''} onChange={e => set('website', e.target.value)} />
          </label>
          <label className="field">{t('Droits')} <span className="field-hint">{t('Facultatif (ex. © 2026 Chapote).')}</span>
            <input className="input" maxLength={255} value={f.copyright || ''} onChange={e => set('copyright', e.target.value)} />
          </label>
        </div>
        <label className="row small" style={{ gap: 8 }}>
          <input type="checkbox" checked={!!f.explicit} onChange={e => set('explicit', e.target.checked)} />{t('Contenu explicite (langage ou sujets pour adultes)')}
        </label>
        <label className="row small" style={{ gap: 8 }}>
          <input type="checkbox" checked={!!f.locked} onChange={e => set('locked', e.target.checked)} />
          {t('Verrouiller le flux (podcast:locked) : personne d’autre ne peut l’importer chez un autre hébergeur.')}
        </label>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn btn-ghost" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : show ? t('Enregistrer') : t('Créer l’émission')}</button>
        </div>
      </form>
    </Sheet>
  )
}
