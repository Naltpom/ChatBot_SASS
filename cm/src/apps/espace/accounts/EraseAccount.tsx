// « Supprimer les données » d'un compte déconnecté (propriétaire seulement), comme l'app (mobile/src/apps/espace/accounts/erase.tsx).
// Choix : les publications à venir seulement, ou toutes (historique compris). Toujours : chiffres, réglages du compte,
// liens avec les archives ; il quitte ses groupes (un groupe vidé est supprimé). Les fichiers des publications supprimées
// quittent le stockage de Chapote au ménage qui suit. Le Google Drive n'est jamais touché, sauf case cochée (la liste de
// ses fichiers s'affiche) ; sa section n'apparaît que s'il y a des fichiers rangés par Chapote dans un Drive. Toujours confirmé par un code reçu par e-mail : c'est irréversible
// (api/src/services/cm_account_data.py).
import { useEffect, useState, type FormEvent } from 'react'
import { PLATFORM_LABEL } from '../../../lib/api'
import { eraseAccount, eraseCode, erasePreview, type ErasePosts, type ErasePreview, type ManagedAccount } from './api'
import { Msg, Sheet, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { useChanged } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'

export function EraseAccountSheet({ a, onClose, onDone }: { a: ManagedAccount; onClose: () => void; onDone: (text: string) => void }) {
  const [posts, setPosts] = useState<ErasePosts>('future')
  const [preview, setPreview] = useState<ErasePreview | null>(null)
  const [drive, setDrive] = useState(false)
  const [ticket, setTicket] = useState<{ ticket: string; email: string } | null>(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const name = a.name || a.username || PLATFORM_LABEL[a.platform]

  const previewChanged = useChanged(posts, a.platform, a.id, a.org_id)
  if (previewChanged) { setPreview(null); setErr('') }
  useEffect(() => {
    let alive = true
    erasePreview(a, posts).then(p => { if (alive) setPreview(p) }).catch(e => { if (alive) setErr((e as Error).message) })
    return () => { alive = false }
  }, [posts, a.platform, a.id, a.org_id]) // eslint-disable-line react-hooks/exhaustive-deps -- a comparé par ses champs : un objet neuf du même compte ne relit pas l'aperçu
  const choiceChanged = useChanged(drive, posts)
  if (choiceChanged) { setTicket(null); setCode('') }

  const sendCode = async () => {
    setBusy('code'); setErr('')
    try { const r = await eraseCode(a); setTicket({ ticket: r.ticket, email: r.email }) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!ticket) { sendCode(); return }
    if (!await confirmDialog({
      message: posts === 'all'
        ? t('Toutes ses publications, ses chiffres et ses réglages seront supprimés de Chapote. C’est définitif.')
        : t('Ses publications à venir, ses chiffres et ses réglages seront supprimés de Chapote. C’est définitif.'),
      confirmLabel: t('Supprimer'), danger: true,
    })) return
    setBusy('erase'); setErr('')
    try {
      const r = await eraseAccount(a, { posts, drive: drive && files > 0, ticket: ticket.ticket, code: code.trim() })
      const parts = [t('Données de {nom} supprimées.', { nom: name })]
      if (r.groups_deleted.length) parts.push(t('Groupe supprimé : {groupes}.', { groupes: r.groups_deleted.join(', ') }))
      if (drive && files > 0) parts.push(t('{n} fichier(s) mis à la corbeille du Drive.', { n: r.drive_files_trashed }))
      onDone(parts.join(' '))
    } catch (ex) { setErr((ex as Error).message) } finally { setBusy(null) }
  }

  const n = preview?.counts
  const files = preview?.drive_files ?? 0
  const ready = !!preview && ticket != null && /^\d{6}$/.test(code.trim())
  return (
    <Sheet title={t('Supprimer les données')} onClose={onClose} labelledBy="erase-title">
      <form className="col" style={{ gap: 14 }} onSubmit={submit}>
        <p className="small muted" style={{ margin: 0 }}>{t('{nom} est déconnecté. Choisissez ce que Chapote supprime :', { nom: name })}</p>
        <fieldset className="col" style={{ gap: 8, border: 0, padding: 0, margin: 0 }}>
          <legend className="sr-only">{t('Publications')}</legend>
          <label className="check">
            <input type="radio" name="erase-posts" checked={posts === 'future'} onChange={() => setPosts('future')} />
            <span><strong>{n ? t('Les publications à venir ({n})', { n: n.future }) : t('Les publications à venir')}</strong><br />
              <span className="tiny muted">{t('Programmées et pas encore publiées : vidéo, légende, couverture et réglages. L’historique publié reste.')}</span></span>
          </label>
          <label className="check">
            <input type="radio" name="erase-posts" checked={posts === 'all'} onChange={() => setPosts('all')} />
            <span><strong>{n ? t('Toutes les publications ({n})', { n: n.all }) : t('Toutes les publications')}</strong><br />
              <span className="tiny muted">{t('Aussi l’historique : publiées, échouées et annulées.')}</span></span>
          </label>
        </fieldset>

        {!preview && !err && <Skeleton h={80} />}
        {preview && (
          <>
            <section className="col" style={{ gap: 4 }}>
              <h3 className="acc-panel-h">{t('Supprimé dans tous les cas')}</h3>
              <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                <li>{t('Les chiffres et statistiques du compte')}</li>
                <li>{t('Ses réglages (mots-clés, assistant) et, s’il y en a, le lien avec vos archives du Drive')}</li>
                <li>{t('Le compte lui-même : il disparaît de la liste')}</li>
              </ul>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Les fichiers des publications supprimées (vidéo, images, son, couverture) sont effacés du stockage de Chapote dans les 24 heures.')}</p>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Ces données disparaissent de Chapote. Une copie masquée est gardée 1 an (obligation légale), puis effacée ; pour un effacement immédiat, écrivez à rgpd@chapote.fr.')}</p>
              {preview.counts.posts_kept_for_others > 0 && <p className="tiny muted" style={{ margin: 0 }}>
                {t('{n} publication(s) commune(s) avec d’autres comptes : seule la part de ce compte est supprimée.', { n: preview.counts.posts_kept_for_others })}</p>}
            </section>
            {preview.groups.length > 0 && (
              <section className="col" style={{ gap: 4 }}>
                <h3 className="acc-panel-h">{t('Groupes')}</h3>
                <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                  {preview.groups.map(g => <li key={g.id}>{g.name} — {g.deleted ? t('supprimé (plus aucun compte dedans)') : t('le compte en est retiré')}</li>)}
                </ul>
              </section>
            )}
            {files > 0 && <section className="col" style={{ gap: 6 }}>
              <h3 className="acc-panel-h">{t('Google Drive')}</h3>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Les fichiers de votre Google Drive ne sont pas touchés, sauf si vous cochez la case.')}</p>
              <label className="check">
                <input type="checkbox" checked={drive} onChange={e => setDrive(e.target.checked)} />
                <span><strong>{t('Supprimer aussi {n} fichier(s) de mon Drive', { n: files })}</strong><br />
                  <span className="tiny muted">{t('Ceux que Chapote y a rangés pour ces publications. Ils vont à la corbeille du Drive (récupérables 30 jours).')}</span></span>
              </label>
              {drive && (
                <ul className="list card" style={{ padding: 10, maxHeight: 220, overflow: 'auto' }}>
                  {preview.drive.map(d => (
                    <li key={d.post_id} className="col" style={{ gap: 0 }}>
                      <span className="small strong">{d.title}</span>
                      <span className="tiny muted">{d.files.map(f => t(f.label)).join(' · ')}
                        {d.folder_url && <> · <a href={d.folder_url} target="_blank" rel="noopener noreferrer">{t('Ouvrir le dossier')} ↗</a></>}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>}
            {ticket && (
                <label className="field">{t('Code reçu à {email}', { email: ticket.email })}
                  <input className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
                         onChange={e => setCode(e.target.value)} autoFocus />
                  <span className="field-hint">{t('Valable 10 minutes.')} <button type="button" className="btn btn-ghost btn-sm" onClick={sendCode}>{t('Renvoyer un code')}</button></span>
                </label>
            )}
          </>
        )}
        <p className="tiny muted" style={{ margin: 0 }}>{t('Action irréversible : un code envoyé à votre adresse e-mail la confirme.')}</p>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          {!ticket
            ? <button className="btn btn-primary grow" disabled={!preview || busy != null}>{t('Recevoir un code par e-mail')}</button>
            : <button className="btn btn-danger grow" disabled={!ready || busy != null}>{t('Supprimer définitivement')}</button>}
        </div>
      </form>
    </Sheet>
  )
}
