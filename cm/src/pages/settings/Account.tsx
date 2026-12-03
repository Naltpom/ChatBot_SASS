// Réglages → Mon compte : nom, e-mail, mot de passe (un compte Google ou Apple n'en a pas : il se connecte par son
// fournisseur), confidentialité et données, puis « Supprimer mon compte » tout en bas. Même compte que chapote.fr : les
// changements valent partout. La vérification en deux étapes et les clés d'accès sont dans « Sécurité et
// connexion » (l'ancienne ancre #2fa y mène).
import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { ApiError, changePassword, deleteAccount, forgotPassword, saveName } from '../../api'
import { Icon, Msg } from '../../components/ui'
import { useSession } from '../../session'
import { t } from '../../i18n'
import { SetHead } from './shared'
import {
  deletionDone, deletionFallback, deletionFallsBackToEmail, deletionNeedsPassword, deletionRequest, deletionSsoHint, deletionWarning,
} from '../../core/account-deletion.ts'
import { SSO_NAME, ssoSource } from '../../core/sso.ts'

type Note = { kind: 'ok' | 'err'; text: string } | null

export default function Account() {
  const { me, refresh, signOut } = useSession()
  const { hash } = useLocation()
  const [note, setNote] = useState<Note>(null)
  const [name, setName] = useState(me?.name || '')
  const [pw, setPw] = useState({ current: '', next: '' })
  const [busy, setBusy] = useState(false)
  // Suppression : confirmation dépliée sous le bouton (mot de passe pour un compte à mot de passe), puis compte fermé.
  const [delOpen, setDelOpen] = useState(false)
  const [delPw, setDelPw] = useState('')
  const [deleted, setDeleted] = useState(false)

  useEffect(() => { if (hash) setTimeout(() => document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' }), 50) }, [hash])

  const run = async (fn: () => Promise<string | void>) => {
    setNote(null); setBusy(true)
    try { const msg = await fn(); if (msg) setNote({ kind: 'ok', text: msg }) }
    catch (e) { setNote({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(false) }
  }
  const onName = (e: FormEvent) => { e.preventDefault(); run(async () => { await saveName(name.trim()); await refresh(); return t('Nom enregistré.') }) }
  const onPw = (e: FormEvent) => {
    e.preventDefault()
    run(async () => { await changePassword(pw.current, pw.next); setPw({ current: '', next: '' }); return t('Mot de passe changé.') })
  }
  const sendLink = () => run(async () => { await forgotPassword(me!.email); return t('Un e-mail a été envoyé à {email} : ouvrez le lien pour choisir votre mot de passe.', { email: me!.email }) })
  // Même suppression que l'app (shared/cm-core/account-deletion.ts) : DELETE /api/auth/me, compte fermé tout de
  // suite. L'e-mail à l'adresse RGPD ne sert plus qu'en repli (serveur qui ne sait pas encore supprimer, ou en panne).
  const needsPw = deletionNeedsPassword(me?.auth_source)
  const doDelete = () => run(async () => {
    try {
      await deleteAccount(needsPw ? delPw : undefined)
    } catch (e) {
      if (e instanceof ApiError && deletionFallsBackToEmail(e.status)) {
        window.location.href = deletionRequest(me?.email).href
        return deletionFallback(me?.email, t)
      }
      throw e
    }
    setDeleted(true)
  })
  // Compte créé avec Google ou Apple : pas de mot de passe, la connexion passe par le fournisseur.
  const sso = ssoSource(me?.auth_source)
  if (hash === '#2fa') return <Navigate to="/reglages/securite" replace />
  // Compte fermé : la session n'existe plus côté serveur, on la quitte ici aussi au clic.
  if (deleted) return (
    <>
      <SetHead title={t('Mon compte')} />
      <section className="card col set-card" aria-live="polite">
        <h2>{t('Supprimer mon compte')}</h2>
        <p className="small muted" style={{ margin: 0 }}>{deletionDone(t)}</p>
        <button type="button" className="btn btn-primary" style={{ alignSelf: 'flex-start' }} onClick={() => { void signOut() }}>{t('OK')}</button>
      </section>
    </>
  )

  return (
    <>
      <SetHead title={t('Mon compte')} />
      {note && <Msg kind={note.kind}>{note.text}</Msg>}

      <form className="card col set-card" onSubmit={onName} aria-labelledby="t-prof">
        <h2 id="t-prof">{t('Profil')}</h2>
        <label className="field">{t('Nom')}<input className="input" value={name} maxLength={120} onChange={e => setName(e.target.value)} autoComplete="name" /></label>
        <label className="field">{t('E-mail')}<input className="input" value={me?.email || ''} readOnly aria-readonly="true" /></label>
        <button className="btn" disabled={busy || !name.trim() || name.trim() === me?.name}>{t('Enregistrer le nom')}</button>
      </form>

      <section id="mot-de-passe" className="card col set-card" aria-labelledby="t-pw">
        <h2 id="t-pw">{t('Mot de passe')}</h2>
        {sso ? (
          // Pas de « Créer un mot de passe » : le serveur n'envoie aucun lien à un compte Google ou Apple
          // (forgot_password, comptes locaux seulement), la personne aurait attendu un e-mail qui ne vient pas.
          <p className="small muted" style={{ margin: 0 }}>{t('Votre compte a été créé avec {fournisseur} : il n’a pas de mot de passe, la connexion passe par {fournisseur}.', { fournisseur: SSO_NAME[sso] })}</p>
        ) : (
          <form className="col" style={{ gap: 10 }} onSubmit={onPw}>
            <label className="field">{t('Mot de passe actuel')}<input className="input" type="password" value={pw.current} onChange={e => setPw({ ...pw, current: e.target.value })} autoComplete="current-password" required /></label>
            <label className="field">{t('Nouveau mot de passe')}<input className="input" type="password" value={pw.next} minLength={8} onChange={e => setPw({ ...pw, next: e.target.value })} autoComplete="new-password" required />
              <span className="field-hint">{t('8 caractères au moins.')}</span></label>
            <button className="btn btn-primary" disabled={busy || !pw.current || pw.next.length < 8}>{t('Changer le mot de passe')}</button>
            <button type="button" className="btn btn-ghost" disabled={busy} onClick={sendLink}>{t('Mot de passe oublié ? Recevoir un lien')}</button>
          </form>
        )}
      </section>

      {sso === 'google' && (
        <section className="card col set-card" aria-labelledby="t-google">
          <h2 id="t-google">{t('Connexion Google')}</h2>
          <p className="small muted" style={{ margin: 0 }}>{t('Vous vous connectez avec Google ({email}).', { email: me?.email })}</p>
        </section>
      )}
      {sso === 'apple' && (
        <section className="card col set-card" aria-labelledby="t-apple">
          <h2 id="t-apple">{t('Connexion Apple')}</h2>
          <p className="small muted" style={{ margin: 0 }}>{t('Vous vous connectez avec Apple ({email}).', { email: me?.email })}</p>
        </section>
      )}

      <section id="supprimer" className="card col set-card" aria-labelledby="t-data">
        <h2 id="t-data">{t('Confidentialité et données')}</h2>
        <div className="row" style={{ gap: 8 }}>
          <Link to="/privacy" className="btn btn-sm"><Icon name="shield" size={16} />{t('Politique de confidentialité')}</Link>
          <Link to="/terms" className="btn btn-sm"><Icon name="external" size={16} />{t('Conditions d’utilisation')}</Link>
        </div>
        <p className="small muted" style={{ margin: '8px 0 0' }}>{t('Toutes vos données sont supprimées sous 7 jours. Pour un réseau seulement : Comptes → Déconnecter.')}</p>
        {!delOpen ? (
          <button type="button" className="btn btn-ghost btn-danger" style={{ alignSelf: 'flex-start' }} onClick={() => setDelOpen(true)}><Icon name="trash" />{t('Supprimer mon compte')}</button>
        ) : (
          <form className="col" style={{ gap: 10 }} onSubmit={e => { e.preventDefault(); doDelete() }}>
            <p className="small" style={{ margin: 0 }}>{deletionWarning(t)}</p>
            {needsPw
              ? <label className="field">{t('Mot de passe')}<input className="input" type="password" value={delPw} onChange={e => setDelPw(e.target.value)} autoComplete="current-password" required /></label>
              : <p className="small muted" style={{ margin: 0 }}>{deletionSsoHint(me?.auth_source, t)}</p>}
            <div className="row" style={{ gap: 8 }}>
              <button className="btn btn-danger" disabled={busy || (needsPw && !delPw)}><Icon name="trash" />{t('Supprimer mon compte')}</button>
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => { setDelOpen(false); setDelPw('') }}>{t('Annuler')}</button>
            </div>
          </form>
        )}
      </section>
    </>
  )
}
