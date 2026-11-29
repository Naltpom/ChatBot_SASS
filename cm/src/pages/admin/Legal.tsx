// Administration → Textes légaux (/admin/legal) : conditions d'utilisation, confidentialité, conditions de vente.
// Liste : pour chaque texte, la version en vigueur, la prochaine, le suivi (accords, e-mails) et le brouillon.
// Rédaction (?texte=terms) : un brouillon par texte, prérempli avec la version en vigueur (ou le texte d'origine
// du site), puis « Publier » : numéro suivant, plus modifiable ensuite ; e-mail à chaque utilisateur inscrit
// (envoi progressif) et, si demandé, bandeau d'acceptation sur le site et l'app. Règles : api/src/services/cm_legal.py.
import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  deleteLegalDraft, getAdminLegal, publishLegal, saveLegalDraft, type AdminLegal, type DraftFields, type LegalKind, type LegalVersionRow,
} from '../../api/admin'
import { Icon, Msg, Skeleton } from '../../components/ui'
import { confirmDialog } from '../../components/confirm'
import { locale, t } from '../../i18n'
import privacy from '../../legal/privacy.md?raw'
import terms from '../../legal/terms.md?raw'
import privacyEn from '../../legal/privacy.en.md?raw'
import termsEn from '../../legal/terms.en.md?raw'
import { useSaved } from '../settings/shared'
import { AdminHead, BackToAdmin, errorText, useAdmin } from './shared'

/** Texte d'origine du site (src/legal/*.md), point de départ tant qu'aucune version n'est publiée. */
const ORIGIN: Record<LegalKind, { fr: string; en: string }> = {
  terms: { fr: terms, en: termsEn }, privacy: { fr: privacy, en: privacyEn },
  sales: { fr: '# Conditions de vente – Chapote CM\n\n', en: '' },
}
const KINDS: LegalKind[] = ['terms', 'privacy', 'sales']
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0)
/** Date ISO → « 2027-01-01 » (jour local), pour le champ date. */
const dateInput = (iso: string | null) => {
  if (!iso) return ''
  const d = new Date(iso)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** Suivi d'une version publiée : accords et e-mails. */
function Tracking({ v }: { v: LegalVersionRow }) {
  const parts: string[] = []
  if (v.requires_acceptance && v.audience != null) {
    parts.push(t('Accords : {n} sur {total} ({pct} %)', { n: v.accepted ?? 0, total: v.audience, pct: pct(v.accepted ?? 0, v.audience) }))
  }
  if (v.emails) {
    const e = v.emails
    parts.push(e.done ? t('E-mails : {n} envoyés sur {total}', { n: e.sent, total: e.total })
      : t('E-mails : {n} envoyés sur {total}, envoi en cours', { n: e.sent, total: e.total }))
    if (e.failed) parts.push(e.failed > 1 ? t('{n} échecs', { n: e.failed }) : t('1 échec'))
  } else parts.push(t('Sans e-mail'))
  return <span className="tiny muted">{parts.join(' · ')}</span>
}

function DocCard({ d, onEdit }: { d: AdminLegal; onEdit: () => void }) {
  const cur = d.versions.find(v => v.version === d.current)
  const next = d.versions.find(v => v.version === d.upcoming)
  const older = d.versions.filter(v => v !== cur && v !== next)
  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby={`doc-${d.kind}`}>
      <div className="card-head">
        <h2 id={`doc-${d.kind}`} style={{ margin: 0, fontSize: 17 }}>{d.title}</h2>
        {(cur || d.kind !== 'sales') && <Link to={d.url} className="small row-nw" style={{ gap: 4 }}>{t('Voir la page')}<Icon name="external" size={14} /></Link>}
      </div>
      <div className="col" style={{ gap: 6 }}>
        {cur ? (
          <div className="col" style={{ gap: 0 }}>
            <span className="small">{t('En vigueur : version {n}, depuis le {date}', { n: cur.version, date: day(cur.effective_at) })}</span>
            <Tracking v={cur} />
          </div>
        ) : <span className="small muted">{d.kind === 'sales' ? t('Aucune version publiée : le site n’a pas de page de conditions de vente.') : t('Texte d’origine du site (aucune version publiée ici).')}</span>}
        {next && (
          <div className="col" style={{ gap: 0 }}>
            <span className="small">{t('À venir : version {n}, à partir du {date}', { n: next.version, date: day(next.effective_at) })}</span>
            <Tracking v={next} />
          </div>
        )}
        {d.draft && <span className="small"><span className="news-new">{t('Brouillon')}</span> {t('modifié le {date}', { date: day(d.draft.updated_at) })}</span>}
      </div>
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className={`btn btn-sm${d.draft ? ' btn-primary' : ''}`} onClick={onEdit}>
          <Icon name="edit" size={16} />{d.draft ? t('Reprendre le brouillon') : t('Rédiger une nouvelle version')}
        </button>
      </div>
      {older.length > 0 && (
        <details className="notice">
          <summary className="small">{older.length > 1 ? t('{n} versions précédentes', { n: older.length }) : t('1 version précédente')}</summary>
          <ul className="col" style={{ gap: 6, margin: '8px 0 0', padding: 0, listStyle: 'none' }}>
            {older.map(v => (
              <li key={v.id} className="col" style={{ gap: 0 }}>
                <Link to={v.url} className="small">{t('Version {n}, du {date}', { n: v.version, date: day(v.effective_at) })}</Link>
                <Tracking v={v} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

/** Rédaction du brouillon d'un texte, puis publication. */
function Editor({ d, onSaved, onDone }: { d: AdminLegal; onSaved: (list: AdminLegal[]) => void; onDone: (list: AdminLegal[], note?: string) => void }) {
  const run = useAdmin()
  const cur = d.versions.find(v => v.version === (d.upcoming ?? d.current))
  const start = d.draft ?? {
    content: cur?.content ?? ORIGIN[d.kind].fr, content_en: cur ? cur.content_en : ORIGIN[d.kind].en || null,
    summary: null, summary_en: null, effective_at: null, requires_acceptance: false, notify: true,
  }
  const [f, setF] = useState({
    content: start.content, content_en: start.content_en || '', summary: start.summary || '', summary_en: start.summary_en || '',
    effective_at: dateInput(start.effective_at), requires_acceptance: start.requires_acceptance, notify: start.notify,
  })
  const [preview, setPreview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [ok, saved] = useSaved()
  const nextVersion = (d.versions[0]?.version ?? 0) + 1
  const fields = (): DraftFields => ({ ...f, effective_at: f.effective_at || null })
  const go = async (fn: () => Promise<void>) => {
    setBusy(true); setErr('')
    try { await fn() } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  // La liste suit : le brouillon apparaît sur la carte du texte au retour, et « Supprimer le brouillon » s'offre ici.
  const save = () => go(async () => { onSaved(await run(() => saveLegalDraft(d.kind, fields()))); ok() })
  const publish = async () => {
    const mail = f.notify ? t('Chaque utilisateur inscrit recevra un e-mail (envoi progressif, 50 par minute).') : t('Aucun e-mail ne sera envoyé.')
    const accept = f.requires_acceptance ? ` ${t('Un bandeau demandera l’accord de chacun.')}` : ''
    if (!await confirmDialog({ message: `${t('Publier la version {n} ? Elle ne pourra plus être modifiée.', { n: nextVersion })} ${mail}${accept}`, confirmLabel: t('Publier') })) return
    go(async () => {
      await run(() => saveLegalDraft(d.kind, fields()))
      const done = t('Version {n} publiée.', { n: nextVersion })
      onDone(await run(() => publishLegal(d.kind)), f.notify ? `${done} ${t('Les e-mails partent par lots de 50 par minute ; le suivi se met à jour ici.')}` : done)
    })
  }
  const drop = async () => {
    if (!d.draft) { onDone([]); return }
    if (!await confirmDialog({ message: t('Supprimer ce brouillon ?'), confirmLabel: t('Supprimer'), danger: true })) return
    go(async () => onDone(await run(() => deleteLegalDraft(d.kind))))
  }
  const needSummary = (f.notify || f.requires_acceptance) && !f.summary.trim()
  return (
    <>
      <button type="button" className="linkbtn small row-nw" style={{ gap: 4, alignSelf: 'flex-start' }} onClick={() => onDone([])}><Icon name="left" size={16} />{t('Textes légaux')}</button>
      {/* Titre visible aussi sur téléphone (le h1 des en-têtes de page y est caché : la barre du haut dit « Textes légaux »). */}
      <div className="col" style={{ gap: 4 }}>
        <h1 className="admin-edit-title">{t('{title} : version {n}', { title: d.title, n: nextVersion })}</h1>
        <p className="muted" style={{ margin: 0 }}>{d.draft ? t('Brouillon enregistré : invisible des utilisateurs jusqu’à la publication.') : t('Partez de la version actuelle et modifiez ce qui change.')}</p>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      <section className="card col set-card" aria-labelledby="t-change">
        <h2 id="t-change">{t('Ce qui change')}</h2>
        <label className="field">{t('Résumé pour les utilisateurs')}
          <textarea className="input textarea" style={{ minHeight: 80 }} value={f.summary} maxLength={2000} onChange={e => setF({ ...f, summary: e.target.value })}
                    placeholder={t('Ex. : nouvelle rubrique sur l’assistant IA, durée de conservation des vidéos réduite à 30 jours.')} />
          <span className="field-hint">{t('Repris dans l’e-mail et le bandeau. Deux ou trois phrases.')}</span>
        </label>
        <label className="field">{t('Résumé en anglais (facultatif)')}
          <textarea className="input textarea" style={{ minHeight: 64 }} value={f.summary_en} maxLength={2000} onChange={e => setF({ ...f, summary_en: e.target.value })} />
        </label>
        <label className="field">{t('Date d’entrée en vigueur')}
          <input className="input" type="date" value={f.effective_at} onChange={e => setF({ ...f, effective_at: e.target.value })} style={{ maxWidth: 220 }} />
          <span className="field-hint">{t('Vide : dès la publication. Prévenez au moins 30 jours avant un changement important.')}</span>
        </label>
        <label className="check"><input type="checkbox" checked={f.notify} onChange={e => setF({ ...f, notify: e.target.checked })} />
          <span>{t('Prévenir chaque utilisateur par e-mail')}</span></label>
        <label className="check"><input type="checkbox" checked={f.requires_acceptance} onChange={e => setF({ ...f, requires_acceptance: e.target.checked })} />
          <span>{t('Demander l’accord de chacun (bandeau sur le site et l’app, jusqu’à son accord)')}</span></label>
      </section>
      <section className="card col set-card" aria-labelledby="t-text">
        <div className="card-head">
          <h2 id="t-text" style={{ margin: 0 }}>{t('Texte')}</h2>
          <button type="button" className="btn btn-ghost btn-sm" aria-pressed={preview} onClick={() => setPreview(p => !p)}>
            <Icon name={preview ? 'edit' : 'eye'} size={16} />{preview ? t('Modifier') : t('Aperçu')}
          </button>
        </div>
        {preview ? <div className="legal admin-preview"><ReactMarkdown>{f.content}</ReactMarkdown></div> : <>
          <label className="field">{t('Français (Markdown)')}
            <textarea className="input textarea admin-md" value={f.content} onChange={e => setF({ ...f, content: e.target.value })} spellCheck />
            <span className="field-hint">{t('# Titre, ## Rubrique, **gras**, - liste, [lien](https://…). Les ancres des rubriques ne changent pas si leur titre reste le même.')}</span>
          </label>
          <label className="field">{t('Anglais (Markdown, facultatif)')}
            <textarea className="input textarea admin-md" value={f.content_en} onChange={e => setF({ ...f, content_en: e.target.value })} />
            <span className="field-hint">{t('Vide : les visiteurs en anglais lisent le français.')}</span>
          </label>
        </>}
      </section>
      {needSummary && <Msg>{t('Ajoutez un résumé de ce qui change pour pouvoir publier.')}</Msg>}
      <div className="row admin-actions">
        <button type="button" className="btn btn-primary" disabled={busy || !f.content.trim() || needSummary} onClick={publish}>{t('Publier la version {n}', { n: nextVersion })}</button>
        <button type="button" className="btn" disabled={busy || !f.content.trim()} onClick={save}>{t('Enregistrer le brouillon')}</button>
        <button type="button" className="btn btn-ghost btn-danger" disabled={busy} onClick={drop}>{d.draft ? t('Supprimer le brouillon') : t('Annuler')}</button>
      </div>
      {saved}
    </>
  )
}

export default function AdminLegalPage() {
  const run = useAdmin()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const editing = params.get('texte') as LegalKind | null
  const [list, setList] = useState<AdminLegal[] | null>(null)
  const [err, setErr] = useState('')
  const [note, setNote] = useState('')
  useEffect(() => { run(getAdminLegal).then(setList).catch(e => setErr(errorText(e))) }, [run])
  const doc = list?.find(d => d.kind === editing)
  if (doc) {
    return <Editor key={doc.kind} d={doc} onSaved={setList} onDone={(next, msg) => { if (next.length) setList(next); setNote(msg || ''); nav('/admin/legal') }} />
  }
  return (
    <>
      <BackToAdmin />
      <AdminHead title={t('Textes légaux')}>
        {t('Publiez une nouvelle version : les utilisateurs sont prévenus par e-mail et, si vous le demandez, donnent leur accord depuis un bandeau.')}
      </AdminHead>
      {note && <Msg kind="ok">{note}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {!list && !err && <Skeleton h={160} n={3} />}
      {list && KINDS.map(k => list.find(d => d.kind === k)).filter(Boolean).map(d => (
        <DocCard key={d!.kind} d={d!} onEdit={() => { setNote(''); nav(`/admin/legal?texte=${d!.kind}`) }} />
      ))}
    </>
  )
}
