import { FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../AuthContext'
import type { LoginChallenge } from '../types/auth'
import { useIsMobile } from '../hooks/useMediaQuery'
import { errMsg } from '../utils/errors'
import HatIcon from '../components/HatIcon'
import GoogleButton, { GOOGLE_ENABLED } from '../components/GoogleButton'
import { loginPasskey, loginRecovery, loginTotp, passkeysSupported } from '../utils/twofa'

const NAVY = '#1C3F5C'
const INPUT_BASE: React.CSSProperties = {
  width: '100%',
  height: 46,
  border: '1px solid #D8DEE6',
  borderRadius: 12,
  padding: '0 14px',
  fontSize: 15,
  color: '#1E2A32',
  background: '#fff',
  transition: 'border-color .2s, box-shadow .2s',
  fontFamily: 'inherit',
}

// Destination post-connexion : honore un retour mémorisé (ex. écran /authorize
// du plugin WordPress qui a renvoyé l'utilisateur vers le login), sinon
// l'application par défaut. Consommé une seule fois. Rétrocompatible : sans clé
// mémorisée, comportement inchangé (-> /app).
function postLoginDest(): string {
  if (typeof window === 'undefined') return '/app'
  const dest = sessionStorage.getItem('cbsaas_after_login')
  if (dest) { sessionStorage.removeItem('cbsaas_after_login'); return dest }
  return '/app'
}

function Check() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" style={{ flexShrink: 0 }}>
      <path d="M5 12.5l4 4 10-10.5" stroke="#7FE3BE" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export default function Login() {
  const { login, loginWithGoogle } = useAuth()
  const navigate = useNavigate()
  const isMobile = useIsMobile(760)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [remember, setRemember] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  // Challenge 2FA reçu après le 1er facteur (mot de passe / Google) : tant qu'il
  // est posé, on affiche l'étape de vérification au lieu du formulaire.
  const [challenge, setChallenge] = useState<LoginChallenge | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const ch = await login(email, password)
      if (ch) setChallenge(ch)
      else navigate(postLoginDest())
    } catch (err: unknown) {
      setError(errMsg(err, 'Connexion impossible.'))
    } finally {
      setBusy(false)
    }
  }

  async function handleGoogle(credential: string) {
    setError('')
    setBusy(true)
    try {
      const ch = await loginWithGoogle(credential)
      if (ch) setChallenge(ch)
      else navigate(postLoginDest())
    } catch (err: unknown) {
      setError(errMsg(err, 'Connexion Google impossible.'))
    } finally {
      setBusy(false)
    }
  }

  function focus(e: React.FocusEvent<HTMLInputElement>) {
    e.target.style.borderColor = '#2F9E79'
    e.target.style.boxShadow = '0 0 0 3px rgba(47,158,121,.15)'
  }
  function blur(e: React.FocusEvent<HTMLInputElement>) {
    e.target.style.borderColor = '#D8DEE6'
    e.target.style.boxShadow = 'none'
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: isMobile ? 16 : 32,
        background:
          'radial-gradient(circle at 15% 18%, rgba(47,158,121,.08), transparent 45%),' +
          'radial-gradient(circle at 85% 28%, rgba(140,109,255,.07), transparent 45%),' +
          '#F0F2F5',
        fontFamily: "'Inter', system-ui, sans-serif",
        color: '#1E2A32',
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: isMobile ? 440 : 920,
          display: 'grid',
          gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr',
          background: '#fff',
          borderRadius: isMobile ? 22 : 28,
          overflow: 'hidden',
          boxShadow: '0 44px 100px -44px rgba(28,63,92,.42)',
        }}
      >
        {/* Left — navy gradient (masqué en mobile, on garde le formulaire seul) */}
        {!isMobile && (
        <div
          style={{
            background: 'linear-gradient(165deg, #1C3F5C, #15344b)',
            color: '#fff',
            padding: '48px 44px',
            display: 'flex',
            flexDirection: 'column',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                width: 36,
                height: 36,
                borderRadius: 11,
                background: 'rgba(255,255,255,.13)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <HatIcon size={20} color="#fff" />
            </span>
            <span style={{ fontFamily: "'Clash Display', sans-serif", fontWeight: 600, fontSize: 21 }}>Chapote</span>
          </div>
          <h2
            style={{
              fontFamily: "'Clash Display', sans-serif",
              fontWeight: 600,
              fontSize: 30,
              margin: '38px 0 0',
              lineHeight: 1.15,
            }}
          >
            Bon retour 👋
          </h2>
          <p style={{ fontSize: 15, lineHeight: 1.55, color: '#A8C0D0', margin: '12px 0 0' }}>
            Pilotez vos bots hybrides, votre IA et votre relais humain — depuis un seul endroit.
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 13, marginTop: 30 }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: '#D6E2EA' }}>
              <Check />Arbre guidé illimité
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: '#D6E2EA' }}>
              <Check />IA incluse, 100% gratuit
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: '#D6E2EA' }}>
              <Check />Données 100% françaises
            </span>
          </div>
          <div style={{ flex: 1 }} />
          <div style={{ fontSize: 12.5, color: '#7FA0B5', marginTop: 30 }}>
            🇫🇷 Hébergement français · Conforme RGPD
          </div>
        </div>
        )}

        {/* Right — form */}
        <div style={{ padding: isMobile ? '32px 22px' : '48px 44px', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
          {challenge ? (
            <TwoFAStep
              challenge={challenge}
              onCancel={() => { setChallenge(null); setError('') }}
              onSuccess={() => navigate(postLoginDest())}
            />
          ) : (
          <>
          <h3 style={{ fontFamily: "'Clash Display', sans-serif", fontWeight: 600, fontSize: 23, margin: '0 0 24px' }}>
            Se connecter
          </h3>

          <form onSubmit={submit}>
            <label htmlFor="login-email" style={{ display: 'block', fontSize: 13, fontWeight: 600, marginBottom: 7 }}>Email</label>
            <input
              id="login-email"
              type="email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              onFocus={focus}
              onBlur={blur}
              required
              autoComplete="email"
              aria-invalid={error ? true : undefined}
              placeholder="vous@entreprise.fr"
              style={INPUT_BASE}
            />

            <label htmlFor="login-password" style={{ display: 'block', fontSize: 13, fontWeight: 600, margin: '18px 0 7px' }}>Mot de passe</label>
            <input
              id="login-password"
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              onFocus={focus}
              onBlur={blur}
              required
              autoComplete="current-password"
              aria-invalid={error ? true : undefined}
              placeholder="Votre mot de passe"
              style={INPUT_BASE}
            />

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', margin: '16px 0 0' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5, color: '#6B7B8D', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={e => setRemember(e.target.checked)}
                  style={{ accentColor: '#2F9E79', width: 15, height: 15 }}
                />
                Se souvenir de moi
              </label>
              <button type="button" onClick={() => navigate('/forgot-password')} style={{ background: 'none', border: 'none', padding: 0, fontSize: 13.5, color: NAVY, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit' }}>
                Mot de passe oublié ?
              </button>
            </div>

            {error && (
              <div
                role="alert"
                style={{
                  margin: '18px 0 0',
                  padding: '11px 14px',
                  borderRadius: 12,
                  background: 'rgba(232,106,95,.1)',
                  border: '1px solid rgba(232,106,95,.28)',
                  color: '#C0473D',
                  fontSize: 13.5,
                  lineHeight: 1.4,
                }}
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              style={{
                width: '100%',
                height: 48,
                marginTop: 22,
                background: NAVY,
                color: '#fff',
                border: 'none',
                borderRadius: 12,
                fontWeight: 600,
                fontSize: 15.5,
                cursor: busy ? 'default' : 'pointer',
                opacity: busy ? 0.7 : 1,
                transition: 'transform .15s, opacity .15s',
                fontFamily: 'inherit',
              }}
              onMouseEnter={e => { if (!busy) e.currentTarget.style.transform = 'translateY(-1px)' }}
              onMouseLeave={e => { e.currentTarget.style.transform = 'translateY(0)' }}
            >
              {busy ? 'Connexion…' : 'Se connecter'}
            </button>
          </form>

          {GOOGLE_ENABLED && (
            <>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14, margin: '22px 0' }}>
                <span style={{ flex: 1, height: 1, background: '#E8ECF0' }} />
                <span style={{ fontSize: 12.5, color: '#9AA7B4' }}>ou</span>
                <span style={{ flex: 1, height: 1, background: '#E8ECF0' }} />
              </div>

              <GoogleButton onCredential={handleGoogle} onError={setError} />
            </>
          )}

          <p style={{ textAlign: 'center', fontSize: 14, color: '#6B7B8D', margin: '24px 0 0' }}>
            Pas encore de compte ?{' '}
            <Link to="/register" style={{ color: NAVY, fontWeight: 600, textDecoration: 'none' }}>
              Créer un compte gratuitement
            </Link>
          </p>
          </>
          )}
        </div>
      </div>
    </div>
  )
}

// Étape « 2nd facteur » : code TOTP, passkey, ou code de secours. Échange le
// challenge contre un vrai token (finish2fa) puis laisse le parent naviguer.
// Aussi la re-vérification d'une session ouverte (components/StepUpHost.tsx, même
// challenge via /api/auth/2fa/step-up) : `heading` false (titre porté par la fenêtre),
// `cancelLabel` pour fermer au lieu de revenir au mot de passe.
export function TwoFAStep({ challenge, onCancel, onSuccess, heading = true, cancelLabel = '← Retour' }: {
  challenge: Pick<LoginChallenge, 'challenge' | 'methods'>
  onCancel: () => void
  onSuccess: () => void
  heading?: boolean
  cancelLabel?: string
}) {
  const { finish2fa } = useAuth()
  const [code, setCode] = useState('')
  const [recoveryMode, setRecoveryMode] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const canPasskey = challenge.methods.passkey && passkeysSupported()

  async function run(fn: () => Promise<any>, fallback: string) {
    setError(''); setBusy(true)
    try { const r = await fn(); finish2fa(r); onSuccess() }
    catch (err: unknown) { setError(errMsg(err, fallback)) }
    finally { setBusy(false) }
  }

  function submitCode(e: FormEvent) {
    e.preventDefault()
    run(() => recoveryMode
      ? loginRecovery(challenge.challenge, code)
      : loginTotp(challenge.challenge, code), 'Code invalide.')
  }

  return (
    <div>
      {heading && (
        <h3 style={{ fontFamily: "'Clash Display', sans-serif", fontWeight: 600, fontSize: 23, margin: '0 0 8px' }}>
          Vérification en deux étapes
        </h3>
      )}
      <p style={{ fontSize: 13.5, color: '#6B7B8D', margin: '0 0 22px', lineHeight: 1.5 }}>
        {recoveryMode
          ? 'Saisissez un de vos codes de secours à usage unique.'
          : 'Saisissez le code à 6 chiffres de votre application d’authentification.'}
      </p>

      {canPasskey && !recoveryMode && (
        <>
          <button type="button" disabled={busy}
                  onClick={() => run(() => loginPasskey(challenge.challenge), 'Échec de la passkey.')}
                  style={{ width: '100%', height: 48, background: '#fff', color: NAVY, border: `1px solid ${NAVY}`,
                           borderRadius: 12, fontWeight: 600, fontSize: 15, cursor: busy ? 'default' : 'pointer',
                           fontFamily: 'inherit', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 9 }}>
            🔑 Utiliser une passkey
          </button>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, margin: '18px 0' }}>
            <span style={{ flex: 1, height: 1, background: '#E8ECF0' }} />
            <span style={{ fontSize: 12.5, color: '#9AA7B4' }}>ou un code</span>
            <span style={{ flex: 1, height: 1, background: '#E8ECF0' }} />
          </div>
        </>
      )}

      <form onSubmit={submitCode}>
        <input
          type="text"
          inputMode={recoveryMode ? 'text' : 'numeric'}
          autoComplete="one-time-code"
          aria-label={recoveryMode ? 'Code de secours' : 'Code de vérification à 6 chiffres'}
          aria-invalid={error ? true : undefined}
          value={code}
          onChange={e => setCode(e.target.value)}
          placeholder={recoveryMode ? 'abcde-fghij' : '123456'}
          autoFocus
          style={{ ...INPUT_BASE, letterSpacing: recoveryMode ? 'normal' : '.3em', textAlign: 'center', fontSize: 18 }}
        />
        {error && (
          <div role="alert" style={{ margin: '16px 0 0', padding: '11px 14px', borderRadius: 12,
                        background: 'rgba(232,106,95,.1)', border: '1px solid rgba(232,106,95,.28)',
                        color: '#C0473D', fontSize: 13.5, lineHeight: 1.4 }}>
            {error}
          </div>
        )}
        <button type="submit" disabled={busy || !code.trim()}
                style={{ width: '100%', height: 48, marginTop: 18, background: NAVY, color: '#fff', border: 'none',
                         borderRadius: 12, fontWeight: 600, fontSize: 15.5, fontFamily: 'inherit',
                         cursor: busy || !code.trim() ? 'default' : 'pointer', opacity: busy || !code.trim() ? 0.7 : 1 }}>
          {busy ? 'Vérification…' : 'Valider'}
        </button>
      </form>

      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 18, fontSize: 13.5 }}>
        <button type="button" onClick={onCancel}
                style={{ background: 'none', border: 'none', padding: 0, color: '#6B7B8D', cursor: 'pointer', fontFamily: 'inherit' }}>
          {cancelLabel}
        </button>
        {challenge.methods.recovery && (
          <button type="button" onClick={() => { setRecoveryMode(m => !m); setCode(''); setError('') }}
                  style={{ background: 'none', border: 'none', padding: 0, color: NAVY, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit' }}>
            {recoveryMode ? 'Utiliser un code d’app' : 'Utiliser un code de secours'}
          </button>
        )}
      </div>
    </div>
  )
}
