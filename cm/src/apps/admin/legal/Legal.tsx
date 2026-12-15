// Administration → Textes légaux (/admin/legal) : conditions d'utilisation, confidentialité, conditions de vente.
// Liste : pour chaque texte, la version en vigueur, la prochaine, le suivi (accords, e-mails) et le brouillon.
// Rédaction en pleine page (/admin/legal/terms) : un brouillon par texte, prérempli avec la version en vigueur (ou le texte d'origine
// du site), puis « Publier » : numéro suivant, plus modifiable ensuite ; e-mail à chaque utilisateur inscrit
// (envoi progressif) et, si demandé, bandeau d'acceptation sur le site et l'app. Règles : api/src/cm/apps/admin/legal/service.py.
import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { type AdminLegal, type DraftFields, type LegalKind, type LegalVersionRow } from '../../../lib/admin-public-api'
import { deleteLegalDraft, getAdminLegal, publishLegal, saveLegalDraft } from '../api'
import { Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { dayKey } from '../../../core/socle/dates.ts'
import { locale, t } from '../../../lib/i18n'
import privacy from '../../../legal/privacy.md?raw'
import terms from '../../../legal/terms.md?raw'
import privacyEn from '../../../legal/privacy.en.md?raw'
import termsEn from '../../../legal/terms.en.md?raw'
import { useSaved } from '../../espace/settings'
import { AdminHead, BackTo, Pill, Progress, SectionIcon, errorText, useAdmin, useSaveShortcut } from '../shared'

/** Texte d'origine du site (src/legal/*.md), point de départ tant qu'aucune version n'est publiée. */
const ORIGIN: Record<LegalKind, { fr: string; en: string }> = {
  terms: { fr: terms, en: termsEn }, privacy: { fr: privacy, en: privacyEn },
  sales: { fr: '# Conditions de vente – Chapote CM\n\n', en: '' },
}
const KINDS: LegalKind[] = ['terms', 'privacy', 'sales']
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0)
/** Date ISO → « AAAA-MM-JJ » (jour local), pour le champ date. */
const dateInput = (iso: string | null) => {
  if (!iso) return ''
  const d = new Date(iso)
  return dayKey(d)
}

/** Suivi d'une version publiée : accords et e-mails, en barres. */
function Tracking({ v }: { v: LegalVersionRow }) {
  const e = v.emails
  return (
    <span className="adm-track">
      {v.requires_acceptance && v.audience != null && (
        <span className="adm-track-row">
          <span className="tiny">{t('Accords')}</span>
          <Progress value={v.accepted ?? 0} max={v.audience} tone="ok" label={t('Accords')} />
          <span className="tiny muted num">{t('{n} sur {total} ({pct} %)', { n: v.accepted ?? 0, total: v.audience, pct: pct(v.accepted ?? 0, v.audience) })}</span>
        </span>
      )}
      {e ? (
        <span className="adm-track-row">
          <span className="tiny">{t('E-mails')}</span>
          <Progress value={e.sent} max={e.total} tone={e.done ? 'info' : 'warn'} label={t('E-mails')} />
          <span className="tiny muted num">
            {e.done ? t('{n} sur {total}', { n: e.sent, total: e.total }) : t('{n} sur {total}, envoi en cours', { n: e.sent, total: e.total })}
            {e.failed ? ` · ${e.failed > 1 ? t('{n} échecs', { n: e.failed }) : t('1 échec')}` : ''}
          </span>
        </span>
      ) : <span className="tiny muted">{t('Sans e-mail')}</span>}
    </span>
  )
}

/** Bloc d'une version (en vigueur ou à venir) : numéro, date, suivi. */
function VersionBlock({ v, kind }: { v: LegalVersionRow; kind: 'current' | 'next' }) {
  return (
    <div className={`adm-ver adm-ver-${kind}`}>
      <span className="adm-ver-n">v{v.version}</span>
      <div className="col" style={{ gap: 6, minWidth: 0, flex: 1 }}>
        <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
          {kind === 'current' ? <Pill tone="ok" dot>{t('En vigueur')}</Pill> : <Pill tone="info" dot>{t('À venir')}</Pill>}
          <span className="small muted">{kind === 'current' ? t('depuis le {date}', { date: day(v.effective_at) }) : t('à partir du {date}', { date: day(v.effective_at) })}</span>
          <Link to={v.url} className="small row-nw adm-ver-link" style={{ gap: 4 }}>{t('Lire')}<Icon name="external" size={13} /></Link>
        </span>
        <Tracking v={v} />
      </div>
    </div>
  )
}

function DocCard({ d }: { d: AdminLegal }) {
  const cur = d.versions.find(v => v.version === d.current)
  const next = d.versions.find(v => v.version === d.upcoming)
  const older = d.versions.filter(v => v !== cur && v !== next)
  return (
    <section className="card col adm-doc" aria-labelledby={`doc-${d.kind}`}>
      <div className="adm-doc-head">
        <SectionIcon icon="shield" tone="var(--g-indigo)" size={36} />
        <div className="col" style={{ gap: 2, flex: 1, minWidth: 0 }}>
          <h2 id={`doc-${d.kind}`}>{d.title}</h2>
          <span className="tiny muted">{d.versions.length ? (d.versions.length > 1 ? t('{n} versions publiées', { n: d.versions.length }) : t('1 version publiée')) : t('Aucune version publiée')}</span>
        </div>
        {(cur || d.kind !== 'sales') && <Link to={d.url} className="btn btn-ghost btn-sm icon-btn" aria-label={t('Voir la page')} title={t('Voir la page')}><Icon name="external" size={16} /></Link>}
      </div>
      {cur ? <VersionBlock v={cur} kind="current" />
        : <p className="adm-ver adm-ver-origin small muted">{d.kind === 'sales' ? t('Aucune version publiée : le site n’a pas de page de conditions de vente.') : t('Texte d’origine du site (aucune version publiée ici).')}</p>}
      {next && <VersionBlock v={next} kind="next" />}
      {d.draft && (
        <div className="adm-draft">
          <Pill tone="warn" dot>{t('Brouillon')}</Pill>
          <span className="small muted">{t('modifié le {date}', { date: day(d.draft.updated_at) })}</span>
        </div>
      )}
      <div className="adm-doc-foot">
        <Link to={`/admin/legal/${d.kind}`} className={`btn btn-sm${d.draft ? ' btn-primary' : ''}`}>
          <Icon name="edit" size={16} />{d.draft ? t('Reprendre le brouillon') : t('Rédiger une nouvelle version')}
        </Link>
        {older.length > 0 && (
          <details className="adm-older">
            <summary className="small">{older.length > 1 ? t('{n} versions précédentes', { n: older.length }) : t('1 version précédente')}</summary>
            <ol className="adm-timeline">
              {older.map(v => (
                <li key={v.id}>
                  <Link to={v.url} className="small strong">{t('Version {n}, du {date}', { n: v.version, date: day(v.effective_at) })}</Link>
                  <Tracking v={v} />
                </li>
              ))}
            </ol>
          </details>
        )}
      </div>
    </section>
  )
}

/** Rédaction du brouillon d'un texte, puis publication : texte à gauche, « ce qui change » à droite. */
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
  const [tab, setTab] = useState<'fr' | 'en' | 'preview'>('fr')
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
  const save = () => { if (!busy && f.content.trim()) go(async () => { onSaved(await run(() => saveLegalDraft(d.kind, fields()))); ok() }) }
  useSaveShortcut(save)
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
    <div className="adm-page">
      <BackTo to="/admin/legal" label={t('Textes légaux')} />
      <div className="adm-page-head">
        <div className="col" style={{ gap: 4, minWidth: 0 }}>
          <h1 className="adm-edit-title">{t('{title} : version {n}', { title: d.title, n: nextVersion })}</h1>
          <p className="muted small" style={{ margin: 0 }}>{d.draft ? t('Brouillon enregistré : invisible des utilisateurs jusqu’à la publication.') : t('Partez de la version actuelle et modifiez ce qui change.')}</p>
        </div>
        {d.draft && <Pill tone="warn" dot>{t('Brouillon')}</Pill>}
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-editor adm-editor-legal">
        <div className="adm-editor-main">
          <section className="card col adm-form-card" aria-labelledby="t-text">
            <div className="field-row">
              <h2 id="t-text" className="adm-side-title">{t('Texte')}</h2>
              <Seg<'fr' | 'en' | 'preview'> label={t('Texte')} value={tab} onChange={setTab}
                                            options={[['fr', t('Français')], ['en', t('Anglais')], ['preview', t('Aperçu')]]} />
            </div>
            {tab === 'preview' && <div className="legal admin-preview adm-md-preview"><ReactMarkdown>{f.content}</ReactMarkdown></div>}
            {tab === 'fr' && (
              <label className="field"><span className="sr-only">{t('Français (Markdown)')}</span>
                <textarea className="input textarea admin-md adm-md-tall" value={f.content} onChange={e => setF({ ...f, content: e.target.value })} spellCheck />
                <span className="field-hint">{t('# Titre, ## Rubrique, **gras**, - liste, [lien](https://…). Les ancres des rubriques ne changent pas si leur titre reste le même.')}</span>
              </label>
            )}
            {tab === 'en' && (
              <label className="field"><span className="sr-only">{t('Anglais (Markdown, facultatif)')}</span>
                <textarea className="input textarea admin-md adm-md-tall" value={f.content_en} onChange={e => setF({ ...f, content_en: e.target.value })} />
                <span className="field-hint">{t('Vide : les visiteurs en anglais lisent le français.')}</span>
              </label>
            )}
          </section>
        </div>
        <aside className="adm-editor-side adm-sticky">
          <section className="card col adm-side-card" aria-labelledby="t-change">
            <h2 id="t-change" className="adm-side-title">{t('Ce qui change')}</h2>
            <label className="field">{t('Résumé pour les utilisateurs')}
              <textarea className="input textarea" style={{ minHeight: 96 }} value={f.summary} maxLength={2000} onChange={e => setF({ ...f, summary: e.target.value })}
                        placeholder={t('Ex. : nouvelle rubrique sur l’assistant IA, durée de conservation des vidéos réduite à 30 jours.')} />
              <span className="field-hint">{t('Repris dans l’e-mail et le bandeau. Deux ou trois phrases.')}</span>
            </label>
            <label className="field">{t('Résumé en anglais (facultatif)')}
              <textarea className="input textarea" style={{ minHeight: 72 }} value={f.summary_en} maxLength={2000} onChange={e => setF({ ...f, summary_en: e.target.value })} />
            </label>
          </section>
          <section className="card col adm-side-card" aria-labelledby="t-pub">
            <h2 id="t-pub" className="adm-side-title">{t('Publication')}</h2>
            <label className="field">{t('Date d’entrée en vigueur')}
              <input className="input" type="date" value={f.effective_at} onChange={e => setF({ ...f, effective_at: e.target.value })} />
              <span className="field-hint">{t('Vide : dès la publication. Prévenez au moins 30 jours avant un changement important.')}</span>
            </label>
            <label className="adm-switch"><input type="checkbox" checked={f.notify} onChange={e => setF({ ...f, notify: e.target.checked })} />
              <span>{t('Prévenir chaque utilisateur par e-mail')}</span></label>
            <label className="adm-switch"><input type="checkbox" checked={f.requires_acceptance} onChange={e => setF({ ...f, requires_acceptance: e.target.checked })} />
              <span>{t('Demander l’accord de chacun (bandeau sur le site et l’app, jusqu’à son accord)')}</span></label>
          </section>
          {needSummary && <Msg>{t('Ajoutez un résumé de ce qui change pour pouvoir publier.')}</Msg>}
        </aside>
      </div>
      <div className="actionbar adm-actionbar">
        <button type="button" className="btn btn-ghost btn-danger only-desktop" disabled={busy} onClick={drop}>{d.draft ? t('Supprimer le brouillon') : t('Annuler')}</button>
        <div className="row-nw adm-actionbar-btns">
          <button type="button" className="btn btn-ghost btn-danger icon-btn only-mobile" disabled={busy} onClick={drop} aria-label={d.draft ? t('Supprimer le brouillon') : t('Annuler')}><Icon name={d.draft ? 'trash' : 'close'} /></button>
          <button type="button" className="btn" disabled={busy || !f.content.trim()} onClick={save}><span className="only-desktop">{t('Enregistrer le brouillon')}</span><span className="only-mobile">{t('Brouillon')}</span></button>
          <button type="button" className="btn btn-primary" disabled={busy || !f.content.trim() || needSummary} onClick={publish}><span className="only-desktop">{t('Publier la version {n}', { n: nextVersion })}</span><span className="only-mobile">{t('Publier v{n}', { n: nextVersion })}</span></button>
        </div>
      </div>
      {saved}
    </div>
  )
}

export default function AdminLegalPage() {
  const run = useAdmin()
  const nav = useNavigate()
  const { kind } = useParams()
  const [params] = useSearchParams()
  const [list, setList] = useState<AdminLegal[] | null>(null)
  const [err, setErr] = useState('')
  const [note, setNote] = useState('')
  useEffect(() => { run(getAdminLegal).then(setList).catch(e => setErr(errorText(e))) }, [run])
  // Ancienne adresse de l'éditeur (?texte=terms) : vers /admin/legal/terms.
  const old = params.get('texte')
  if (old) return <Navigate to={`/admin/legal/${old}`} replace />
  if (kind) {
    const doc = list?.find(d => d.kind === kind)
    if (!list) return err ? <Msg kind="err">{err}</Msg> : <div className="adm-page"><Skeleton h={48} style={{ maxWidth: 320 }} /><Skeleton h={420} /></div>
    if (!doc) return <Navigate to="/admin/legal" replace />
    return <Editor key={doc.kind} d={doc} onSaved={setList} onDone={(next, msg) => { if (next.length) setList(next); setNote(msg || ''); nav('/admin/legal') }} />
  }
  return (
    <>
      <AdminHead title={t('Textes légaux')}>
        {t('Publiez une nouvelle version : les utilisateurs sont prévenus par e-mail et, si vous le demandez, donnent leur accord depuis un bandeau.')}
      </AdminHead>
      {note && <Msg kind="ok">{note}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {!list && !err && <div className="adm-docs"><Skeleton h={220} n={3} /></div>}
      {list && (
        <div className="adm-docs">
          {KINDS.map(k => list.find(d => d.kind === k)).filter(d => d !== undefined).map(d => <DocCard key={d.kind} d={d} />)}
        </div>
      )}
    </>
  )
}
