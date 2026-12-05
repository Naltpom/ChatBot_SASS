// Réglages → Mon compte : nom, e-mail, mot de passe (création d'un mot de passe pour un compte Google, aucun pour un
// compte Apple), « Se déconnecter de partout », confidentialité et données, puis « Supprimer mon compte » tout en bas.
// Même compte que chapote.fr : les changements valent partout. La vérification en deux étapes et les clés d'accès sont
// dans « Sécurité et connexion », où l'ancre #2fa redirige.
import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { changePassword, forgotPasswordFor, saveName } from '../../api'
import { Icon, Msg } from '../../components/ui'
import { confirmDialog } from '../../components/confirm'
import { passwordSection } from '../../core/sso.ts'
import { useSession } from '../../session'
import { t } from '../../i18n'
import { SetHead } from './shared'

const PRIVACY_EMAIL = 'rgpd@chapote.fr'
type Note = { kind: 'ok' | 'err'; text: string } | null

export default function Account() {
  const { me, refresh, signOutAll } = useSession()
  const { hash } = useLocation()
  const [note, setNote] = useState<Note>(null)
  const [name, setName] = useState(me?.name || '')
  const [pw, setPw] = useState({ current: '', next: '' })
  const [pwSent, setPwSent] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const id = hash.slice(1)
    if (id) setTimeout(() => document.querySelector('#' + CSS.escape(id))?.scrollIntoView({ block: 'start' }), 50)
  }, [hash])

  const run = async (fn: () => Promise<string | undefined> | Promise<void>) => {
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
  const sendLink = () => run(async () => { if (!me) return; await forgotPasswordFor(me.email); setPwSent(true); return t('Un e-mail a été envoyé à {email} : ouvrez le lien pour choisir votre mot de passe.', { email: me.email }) })
  const askDelete = async () => {
    if (!await confirmDialog({ message: t('Toutes vos données Chapote seront supprimées sous 7 jours (comptes connectés, planning, bibliothèque, commentaires). Un e-mail de demande va s’ouvrir. Continuer ?'), confirmLabel: t('Continuer'), danger: true })) return
    const subject = encodeURIComponent('Suppression de mon compte Chapote')
    const body = encodeURIComponent(`Bonjour,\n\nJe demande la suppression de mon compte Chapote et de toutes mes données.\nCompte : ${me?.email}\n\nMerci.`)
    window.location.href = `mailto:${PRIVACY_EMAIL}?subject=${subject}&body=${body}`
  }
  const pwSection = passwordSection(me?.auth_source)
  const google = pwSection === 'google'
  if (hash === '#2fa') return <Navigate to="/reglages/securite" replace />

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
        {pwSection === 'apple' ? (
          <p className="small muted" style={{ margin: 0 }}>{t('Compte créé avec Apple : la connexion passe par Apple, sans mot de passe.')}</p>
        ) : google ? (
          pwSent ? <p className="small muted" style={{ margin: 0 }}>{t('Lien envoyé : regardez vos e-mails.')}</p> : <>
            <p className="small muted" style={{ margin: 0 }}>{t('Votre compte a été créé avec Google : il n’a pas de mot de passe. Créez-en un pour pouvoir aussi vous connecter avec votre e-mail.')}</p>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={sendLink}>{t('Créer un mot de passe')}</button>
          </>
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

      {google && (
        <section className="card col set-card" aria-labelledby="t-google">
          <h2 id="t-google">{t('Connexion Google')}</h2>
          <p className="small muted" style={{ margin: 0 }}>{t('Vous vous connectez avec Google ({email}).', { email: me?.email })}</p>
        </section>
      )}

      <section id="sessions" className="card col set-card" aria-labelledby="t-sessions">
        <h2 id="t-sessions">{t('Se déconnecter de partout')}</h2>
        <p className="small muted" style={{ margin: 0 }}>{t('chapote.fr, music et cm sur cet appareil')}</p>
        <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={() => signOutAll()}><Icon name="logout" />{t('Se déconnecter de partout')}</button>
      </section>

      <section id="supprimer" className="card col set-card" aria-labelledby="t-data">
        <h2 id="t-data">{t('Confidentialité et données')}</h2>
        <div className="row" style={{ gap: 8 }}>
          <Link to="/privacy" className="btn btn-sm"><Icon name="shield" size={16} />{t('Politique de confidentialité')}</Link>
          <Link to="/terms" className="btn btn-sm"><Icon name="external" size={16} />{t('Conditions d’utilisation')}</Link>
        </div>
        <p className="small muted" style={{ margin: '8px 0 0' }}>{t('Toutes vos données sont supprimées sous 7 jours. Pour un réseau seulement : Comptes → Déconnecter.')}</p>
        <button type="button" className="btn btn-ghost btn-danger" style={{ alignSelf: 'flex-start' }} onClick={askDelete}><Icon name="trash" />{t('Supprimer mon compte')}</button>
      </section>
    </>
  )
}
