// Suppression du compte : page publique (lien exigé par Google Play pour l'app Ghost Hands), puis connexion et
// confirmation. Le compte est le compte Chapote partagé : la suppression passe par DELETE /api/auth/me.
import { useEffect, useState, type FormEvent } from 'react'
import { ApiError, deleteAccount, getAccount } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { Center } from '../components/ui'
import { AuthForm } from './Account'

const PRIVACY_EMAIL = 'rgpd@chapote.fr'

export default function DeleteAccountPage() {
  const { t } = useI18n()
  const { me, ready, refresh, signOut } = useAuth()
  const [passwordLogin, setPasswordLogin] = useState(true)
  const [password, setPassword] = useState('')
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<{ text: string; reauth: boolean } | null>(null)
  const [done, setDone] = useState(false)

  useEffect(() => { document.title = `${t.delTitle} · Ghost Hands` }, [t])
  useEffect(() => {
    if (!me) return
    getAccount().then(a => setPasswordLogin(a.user.password_login !== false)).catch(() => {})
  }, [me])

  const errors: Record<string, string> = {
    account_admin: t.delErrAdmin, subscription_active: t.delErrSub, organization_has_members: t.delErrTeam,
    reauth_failed: t.delErrPassword, reauth_required: t.delErrReauth,
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null)
    try {
      await deleteAccount(passwordLogin ? password : null)
      setDone(true)
      await refresh()
    } catch (e) {
      const ae = e as ApiError
      setErr({ text: errors[ae.code] || ae.message || t.errGeneric, reauth: ae.code === 'reauth_required' })
    } finally { setBusy(false) }
  }

  if (done) {
    return <main className="thanks"><h1>{t.delDoneTitle}</h1><p>{t.delDoneText}</p></main>
  }
  return (
    <>
      <main className="legal">
        <h1>{t.delTitle}</h1>
        <p>{t.delIntro}</p>
        <h2>{t.delStepsTitle}</h2>
        <ol>{t.delSteps.map(s => <li key={s}>{s}</li>)}</ol>
        <h2>{t.delDataTitle}</h2>
        <ul>{t.delData.map(s => <li key={s}>{s}</li>)}</ul>
        <h2>{t.delKeptTitle}</h2>
        <ul>{t.delKept.map(s => <li key={s}>{s}</li>)}</ul>
        <p>{t.delShared}</p>
        <p>{t.delMail} <a href={`mailto:${PRIVACY_EMAIL}`}>{PRIVACY_EMAIL}</a>.</p>
        {ready && me && (
          <form onSubmit={submit} className="acc-card" style={{ marginTop: 24 }}>
            <h3>{t.delSignedAs}</h3>
            <span>{me.email}</span>
            {passwordLogin && (
              <label>{t.delPassword}
                <input className="field" type="password" value={password} onChange={e => setPassword(e.target.value)}
                       autoComplete="current-password" required /></label>
            )}
            <label style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 8, color: 'var(--ink2)' }}>
              <input type="checkbox" checked={sure} onChange={e => setSure(e.target.checked)} required />
              <span>{t.delConfirm}</span></label>
            {err && <div className="msg err" role="alert">{err.text}</div>}
            <div className="acc-row" style={{ flexWrap: 'wrap', gap: 10 }}>
              <button type="submit" className="btn danger small" disabled={busy || !sure}>{busy ? '…' : t.delButton}</button>
              {err?.reauth && <button type="button" className="btn ghost small" onClick={() => signOut()}>{t.signOut}</button>}
            </div>
          </form>
        )}
      </main>
      {!ready ? <Center>{t.loading}</Center> : !me && <AuthForm />}
    </>
  )
}
