// Connexion avec le compte Chapote (le même que chapote.fr et music.chapote.fr) : Google (bouton, et l'encart
// One Tap qui reconnecte tout seul un habitué), Apple, clé d'accès sans mot de passe (Windows Hello, Touch ID, téléphone),
// ou e-mail + mot de passe ; puis la vérification en deux étapes si elle est activée (TwoFactor).
// Google et Apple créent le compte d'une adresse inconnue : le contexte de la page (`origin: 'login'`, fuseau, langues)
// part avec eux ; pas de Turnstile sur cette page.
// Session perdue en cours d'usage (session.tsx) : un mot l'explique, et la connexion ramène à la page quittée.
import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, type TwoFAChallenge } from '../../../lib/api'
import { login } from '../api'
import { passwordlessLogin } from '../../espace/settings'
import { AppleButton } from '../../espace/settings'
import { GoogleButton } from '../../espace/settings'
import { allowGoogleAuto } from '../../../lib/google-auto'
import { Icon, Msg } from '../../../ui/ui'
import { EXPIRED_KEY, useSession } from '../../../lib/session'
import { passkeysSupported } from '../../../lib/webauthn'
import AuthLayout from './AuthLayout'
import { PasswordInput } from '../../../ui/fields'
import { TwoFactor } from '../../espace/settings'
import { browserLocale, pageContext } from './register-logic'
import { t } from '../../../lib/i18n'
import { track } from '../../../lib/analytics'

export { TwoFactor }

export function useAuthDone() {
  const { refresh } = useSession()
  const [challenge, setChallenge] = useState<TwoFAChallenge | null>(null)
  /** `methode` : pour la mesure d'audience (connexion réussie), absente après une inscription (comptée à part). */
  const done = async (r: unknown, methode?: 'email' | 'google' | 'apple' | 'cle') => {
    const c = r as Partial<TwoFAChallenge>
    if (c?.twofa_required && c.challenge) { setChallenge(c as TwoFAChallenge); return }
    if (methode) track('connexion', { methode })
    allowGoogleAuto()
    await refresh()          // la route /connexion renvoie alors vers ?suite=
  }
  return { challenge, setChallenge, done }
}

/** La session venait d'expirer (ou d'être déconnectée depuis un autre appareil) : dit une fois (effacé à l'affichage). */
function readExpired(): boolean {
  try { return sessionStorage.getItem(EXPIRED_KEY) === '1' } catch { return false }
}

export default function Login() {
  const { googleClientId, appleWebClientId, launchStatus } = useSession()
  // Maintenance : seule l'équipe se connecte (« Connexion équipe ») ; /inscription n'existe pas pendant ce temps.
  const maintenance = !!launchStatus?.maintenance
  const { challenge, setChallenge, done } = useAuthDone()
  const [expired] = useState(readExpired)
  useEffect(() => { try { sessionStorage.removeItem(EXPIRED_KEY) } catch { /* stockage indisponible */ } }, [])
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [keyBusy, setKeyBusy] = useState(false)
  const [keyErr, setKeyErr] = useState('')
  const [context] = useState(() => pageContext('login', browserLocale()))
  const suite = window.location.search

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try { await done(await login(email.trim(), password), 'email') }
    catch (e) {
      const ae = e as ApiError
      setErr(ae.status === 401 ? t('E-mail ou mot de passe incorrect.') : ae.status === 429 ? t('Trop d’essais : patiente quelques minutes.') : ae.message)
    } finally { setBusy(false) }
  }
  const withKey = async () => {
    setKeyErr(''); setKeyBusy(true)
    try { const me = await passwordlessLogin(); if (me) await done(me, 'cle') }
    catch (e) {
      const ae = e as ApiError
      setKeyErr(ae.status === 401 ? t('Clé d’accès non reconnue. Connecte-toi avec ton e-mail, puis ajoute une clé dans Réglages → Sécurité et connexion.')
        : ae.status === 429 ? t('Trop d’essais : patiente quelques minutes.') : ae.message)
    } finally { setKeyBusy(false) }
  }

  return (
    <AuthLayout>
      {challenge ? <TwoFactor challenge={challenge} onDone={done} onBack={() => setChallenge(null)} /> : (
        <>
          <div className="col" style={{ gap: 6 }}>
            <h1>{t('Bon retour')}</h1>
            <p className="muted">{t('Connecte-toi pour retrouver ton planning et tes chiffres.')}</p>
          </div>
          {expired && <Msg>{t('Ta session a expiré : reconnecte-toi, tu retrouveras la page où tu étais.')}</Msg>}
          {(googleClientId || appleWebClientId || passkeysSupported()) && (
            <>
              <div className="col" style={{ gap: 10 }}>
                {googleClientId && <GoogleButton clientId={googleClientId} onResult={r => done(r, 'google')} text="continue_with" oneTap
                                                     context={context} />}
                {appleWebClientId && <AppleButton clientId={appleWebClientId} onResult={r => done(r, 'apple')} context={context} />}
                {passkeysSupported() && (
                  <button type="button" className="btn btn-lg btn-block" disabled={keyBusy} onClick={withKey}>
                    <Icon name="shield" />{keyBusy ? t('Vérification…') : t('Se connecter avec une clé d’accès')}
                  </button>
                )}
                {keyErr && <Msg kind="err">{keyErr}</Msg>}
              </div>
              <div className="divider">{t('ou avec ton e-mail')}</div>
            </>
          )}
          <form className="col" style={{ gap: 16 }} onSubmit={submit} noValidate={false}>
            <label className="field" htmlFor="email">{t('E-mail')}
              <input id="email" className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} required
                     autoComplete="username email" inputMode="email" autoCapitalize="none" spellCheck={false} placeholder={t('toi@exemple.fr')} />
            </label>
            <div className="field">
              <div className="field-row">
                <label htmlFor="password">{t('Mot de passe')}</label>
                <Link to="/mot-de-passe-oublie" className="small" style={{ fontWeight: 500 }}>{t('Oublié ?')}</Link>
              </div>
              <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="current-password" />
            </div>
            {err && <Msg kind="err">{err}</Msg>}
            <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? t('Connexion…') : t('Se connecter')}</button>
          </form>
          {!maintenance && (
            <p className="muted" style={{ textAlign: 'center' }}>
              {t('Pas encore de compte ?')} <Link to={`/inscription${suite}`} style={{ fontWeight: 600 }}>{t('Créer un compte')}</Link>
            </p>
          )}
        </>
      )}
    </AuthLayout>
  )
}
