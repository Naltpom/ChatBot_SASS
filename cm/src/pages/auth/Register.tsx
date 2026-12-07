// Inscription : Google ou Apple en un clic, ou e-mail + mot de passe (rien d'autre : le nom vient de l'e-mail, modifiable ensuite).
// E-mail vérifié quand on quitte le champ ; critère du mot de passe coché pendant la frappe ; rappel du choix fait
// dans la démo de la page d'accueil. Le compte créé est un compte
// Chapote (espace perso) valable aussi sur chapote.fr et music.chapote.fr.
// Anti-robot de l'inscription par e-mail : Turnstile si la config publique donne une clé, champ piège, temps passé sur
// le formulaire. Google et Apple emportent le jeton Turnstile seulement s'il est déjà prêt : il est noté par l'API,
// jamais attendu ni bloquant. Chaque création de compte joint le contexte de la page (fuseau, langues).
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getAiPublic, publicConfig, putAiConsent, register, type AiPublic } from '../../api'
import AppleButton from '../../components/AppleButton'
import GoogleButton from '../../components/GoogleButton'
import { Msg } from '../../components/ui'
import { useSession } from '../../session'
import AuthLayout, { PasswordStrength } from './AuthLayout'
import { PasswordInput } from './fields'
import { TwoFactor, useAuthDone } from './Login'
import { markNewAccount, WELCOME_STEPS } from '../../onboarding'
import { inClassique } from '../../parcours'
import { demoChoiceText, readDemoChoice } from '../../landing/Demo'
import { t } from '../../i18n'
import '../../launch.css'
import { track } from '../../analytics'
import { turnstileSiteKey } from '../../core/sso.ts'
import { browserLocale, needsConfigReload, needsWidgetReset, pageContext, readyToSend, signupGuard, signupRefusal } from './register-logic'
import { useTurnstile } from './turnstile'

const EMAIL_OK = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/
const emailProblem = (v: string) => !v.trim() ? t('Indique ton e-mail.') : !v.includes('@') ? t('Il manque le @ (ex. toi@exemple.fr).') : !EMAIL_OK.test(v.trim()) ? t('Adresse incomplète : vérifie la partie après le @ (ex. toi@exemple.fr).') : ''

export default function Register() {
  const { googleClientId, appleWebClientId, appUrl, launchStatus } = useSession()
  // Bêta privée (CM_APP_AVAILABLE=false) : le compte créé arrive sur la liste d'attente.
  // Arrivé par le parcours caché « classique » (cm/src/parcours.ts) : l'accès bêta est donné à l'inscription.
  const beta = launchStatus ? !launchStatus.available && !inClassique() : false
  const { challenge, setChallenge, done } = useAuthDone()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState<React.ReactNode>('')
  const [busy, setBusy] = useState(false)
  const [emailErr, setEmailErr] = useState('')
  const demo = useMemo(() => readDemoChoice(), [])
  const [website, setWebsite] = useState('')
  const [startedAt] = useState(() => Date.now())
  // undefined tant que la config publique n'est pas lue ; null si elle ne donne pas de clé (ou ne répond pas).
  const [siteKey, setSiteKey] = useState<string | null | undefined>(undefined)
  const loadSiteKey = useCallback(() => { publicConfig().then(c => setSiteKey(turnstileSiteKey(c))).catch(() => setSiteKey(null)) }, [])
  useEffect(loadSiteKey, [loadSiteKey])
  const [waiting, setWaiting] = useState(false)
  const { box: captchaBox, token: captchaToken, failed: captchaFailed, reset: resetCaptcha } = useTurnstile(siteKey, 'cm-signup')
  const [context] = useState(() => pageContext('register', browserLocale()))
  // Un jeton ne se vérifie qu'une fois : emporté par Google ou Apple, il laisse place à un nouveau défi pour l'e-mail.
  const ssoToken = () => {
    const token = captchaToken
    if (token) resetCaptcha()
    return token
  }
  // Accord IA : case SÉPARÉE, facultative, non cochée (docs/CM_MCP.md §3). Seulement si la fonction est proposée,
  // et jamais pendant la bêta privée : sur la liste d'attente, l'assistant n'est pas utilisable (demandé plus tard,
  // dans Réglages ou dans le chat).
  const [ai, setAi] = useState<AiPublic | null>(null)
  const [aiOk, setAiOk] = useState(false)
  useEffect(() => { if (!beta) getAiPublic().then(setAi).catch(() => setAi(null)) }, [beta])
  const askAi = !beta && !!ai?.enabled
  const saveAi = async () => { if (askAi && aiOk) await putAiConsent({ enabled: true, source: 'inscription' }).catch(() => { /* réglable ensuite */ }) }
  const suite = window.location.search
  const legal = appUrl.replace(/\/$/, '') + '/legal'
  const ssoSignedUp = (methode: 'google' | 'apple') => async (r: unknown) => {
    markNewAccount(); track('inscription_terminee', { methode }); await saveAi(); return done(r)
  }
  const googleSignup = googleClientId && <GoogleButton clientId={googleClientId} onResult={ssoSignedUp('google')} text="signup_with"
    context={context} turnstileToken={ssoToken} />

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setWaiting(false)
    const pb = emailProblem(email)
    if (pb) { setEmailErr(pb); document.querySelector<HTMLElement>('#email')?.focus(); return }
    if (password.length < 8) { setErr(t('Mot de passe trop court : 8 caractères minimum.')); return }
    if (!readyToSend(siteKey, captchaToken)) { setWaiting(true); return }
    const sentToken = captchaToken
    setBusy(true)
    try {
      const res = await register(email.trim().split('@')[0], email.trim(), password, signupGuard(sentToken, website, startedAt, Date.now(), context))
      markNewAccount()
      track('inscription_terminee', { methode: 'email' })
      await saveAi()
      await done(res)
    }
    catch (e) {
      const ae = e as ApiError
      if (needsWidgetReset(siteKey, sentToken)) resetCaptcha()
      const refusal = signupRefusal(ae)
      if (refusal === 'signup_rejected') setWebsite('')
      if (needsConfigReload(siteKey, refusal)) { setSiteKey(undefined); loadSiteKey() }
      // Adresse déjà prise : le message de l'API (« Un compte Chapote existe déjà avec cette adresse… ») ; un compte
      // chapote.fr ou music est le même compte Chapote : on propose de se connecter avec lui.
      setErr(ae.status === 409 ? <>
        {ae.message || t('Un compte existe déjà avec cet e-mail.')}{' '}
        {t('Ton compte Chapote (chapote.fr, music) marche aussi ici.')}{' '}
        <Link to={`/connexion${suite}`} style={{ fontWeight: 600 }}>{t('Se connecter avec mon compte Chapote')}</Link>
      </> : refusal === 'captcha_failed' ? t('La vérification anti-robot a échoué. Réessaie.')
        : refusal === 'signup_rejected' ? t('Inscription refusée par la protection anti-robot. Vérifie qu’aucune extension ni remplissage automatique n’a rempli le formulaire à ta place, puis réessaie dans quelques secondes.')
        : ae.message)
    } finally { setBusy(false) }
  }

  return (
    <AuthLayout aside={<h2>{t('Planifiez une fois.')}<br /><span className="em">{t('Publiez partout.')}</span></h2>}>
      {challenge ? <TwoFactor challenge={challenge} onDone={done} onBack={() => setChallenge(null)} /> : (
        <>
          <ol className="reg-steps" aria-label={t('Étapes')}>
            {beta
              ? <><li className="on" aria-current="step">{t('Compte')}</li><li>{t('Questionnaire')}</li><li>{t('Ton ticket')}</li></>
              : <><li className="on" aria-current="step">{t('Compte')}</li>{WELCOME_STEPS.map(l => <li key={l}>{t(l)}</li>)}</>}
          </ol>
          <div className="col" style={{ gap: 6 }}>
            {beta && <p className="lp-beta"><i aria-hidden="true" />{launchStatus?.waitlist_count
              ? t('Bêta privée · {n} personnes déjà sur la liste', { n: launchStatus.waitlist_count })
              : t('Bêta privée')}</p>}
            <h1>{beta ? t('Rejoindre la bêta') : t('Créer un compte')}</h1>
            <p className="muted">{beta
              ? t('Crée ton compte pour réserver ta place. J’ouvre l’accès par petits groupes.')
              : t('Un e-mail et un mot de passe. Ensuite, quatre étapes rapides : tes informations, tes comptes, Google Drive, ta première vidéo.')}</p>
          </div>
          {demo && <p className="reg-demo">{t('Comme dans la démo, tu pourras programmer sur {choice}. Crée ton compte pour le faire avec tes vraies vidéos.', { choice: demoChoiceText(demo) })}</p>}
          {(googleClientId || appleWebClientId) && (
            <>
              {/* L'accord IA coché avant le clic sur Google ou Apple est enregistré aussi (la session est ouverte à ce moment-là). */}
              {appleWebClientId ? (
                <div className="col" style={{ gap: 10 }}>
                  {googleSignup}
                  <AppleButton clientId={appleWebClientId} signup onResult={ssoSignedUp('apple')}
                    context={context} turnstileToken={ssoToken} />
                </div>
              ) : googleSignup}
              <div className="divider">{t('ou avec ton e-mail')}</div>
            </>
          )}
          <form className="col" style={{ gap: 16 }} onSubmit={submit}>
            <label className="field" htmlFor="email">{t('E-mail')}
              <input id="email" className="input" type="email" value={email} required aria-invalid={!!emailErr} aria-describedby={emailErr ? 'email-err' : undefined}
                     onChange={e => { setEmail(e.target.value); if (emailErr) setEmailErr(emailProblem(e.target.value)) }}
                     onBlur={() => email && setEmailErr(emailProblem(email))}
                     autoComplete="email" inputMode="email" autoCapitalize="none" spellCheck={false} placeholder={t('toi@exemple.fr')} />
              {emailErr && <span id="email-err" className="field-err" role="alert">{emailErr}</span>}
            </label>
            <div className="field">
              <label htmlFor="password">{t('Mot de passe')}</label>
              <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="new-password" minLength={8} />
              <p className={`reg-crit${password.length >= 8 ? ' ok' : ''}`}><span aria-hidden="true">{password.length >= 8 ? '✓' : '○'}</span>{password.length >= 8 ? t('Au moins 8 caractères : c’est bon') : t('Au moins 8 caractères ({n}/8)', { n: password.length })}</p>
              <PasswordStrength value={password} />
            </div>
            {/* Piège à robots : hors écran, hors du parcours clavier, sans libellé ni nom qu'un remplissage automatique
                reconnaisse, et signalé aux gestionnaires de mots de passe (1Password, LastPass, Bitwarden, Dashlane). */}
            <div className="hp" aria-hidden="true">
              <label htmlFor="reg-hp">{t('Ne pas remplir')}</label>
              <input id="reg-hp" name="cm_hp_x" tabIndex={-1} autoComplete="off" data-1p-ignore="true" data-lpignore="true"
                     data-bwignore="true" data-form-type="other" value={website} onChange={e => setWebsite(e.target.value)} />
            </div>
            {siteKey && <div ref={captchaBox} />}
            {captchaFailed && <Msg kind="err">{t('La vérification anti-robot ne s’est pas chargée. Recharge la page.')}</Msg>}
            {waiting && !readyToSend(siteKey, captchaToken) && <Msg kind="info">{t('Vérification en cours…')}</Msg>}
            {err && <Msg kind="err">{err}</Msg>}
            {askAi && ai && (
              <label className="check small">
                <input type="checkbox" checked={aiOk} onChange={e => setAiOk(e.target.checked)} />
                <span>{t('Activer l’assistant IA sur mes données (facultatif, traitées par {provider}).', { provider: ai.provider || t('notre prestataire d’IA') })} <Link to="/politique-ia" target="_blank">{t('Politique IA')}</Link></span>
              </label>
            )}
            <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? <><span className="spin" aria-hidden="true" />{t('Création du compte…')}</> : beta ? t('Réserver ma place') : t('Créer mon compte gratuitement')}</button>
            <p className="tiny muted" style={{ textAlign: 'center' }}>
              {t('En créant un compte, tu acceptes les')} <a href={`${legal}/cgu`} target="_blank" rel="noreferrer">{t('conditions d’utilisation')}</a>{' '}
              {t('et la')} <a href={`${legal}/confidentialite`} target="_blank" rel="noreferrer">{t('politique de confidentialité')}</a>.
            </p>
          </form>
          <p className="muted" style={{ textAlign: 'center' }}>
            {t('Déjà un compte ?')} <Link to={`/connexion${suite}`} style={{ fontWeight: 600 }}>{t('Se connecter')}</Link>
          </p>
        </>
      )}
    </AuthLayout>
  )
}
