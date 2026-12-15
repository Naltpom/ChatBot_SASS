// Deuxième étape de la connexion (vérification en deux étapes) : clé d'accès (empreinte, visage, Windows Hello),
// code de l'application d'authentification ou code de secours. Sert à la connexion (« C'est mon appareil », cochée
// par défaut : plus rien n'est demandé sur ce navigateur pendant 14 jours) et à la re-vérification d'une session
// déjà ouverte (apps/espace/settings/StepUp.tsx : pas de case, la session reste la même).
import { useState, type FormEvent } from 'react'
import type { ApiError, Me, TwoFAChallenge } from '../../../lib/api'
import { codeLogin, passkeyLogin } from './security-api'
import { Icon, Msg } from '../../../ui/ui'
import { passkeysSupported } from '../../../lib/webauthn'
import { t } from '../../../lib/i18n'

function codeError(e: unknown): string {
  const ae = e as ApiError
  if (ae.status === 401) return t('Code incorrect ou expiré.')
  if (ae.status === 429) return t('Trop d’essais : patiente quelques minutes.')
  return ae.message
}

export function TwoFactor({ challenge, onDone, onBack, backLabel, mode = 'login' }: {
  challenge: TwoFAChallenge
  onDone: (r: Me) => Promise<void> | void
  onBack?: () => void
  backLabel?: string
  /** 'stepup' : dans une fenêtre (titre déjà affiché), sans la case « C'est mon appareil ». */
  mode?: 'login' | 'stepup'
}) {
  const { methods } = challenge
  const canKey = methods.passkey && passkeysSupported()
  const hasCode = methods.totp || methods.recovery
  const [useCode, setUseCode] = useState(!canKey)
  const [code, setCode] = useState('')
  const [recovery, setRecovery] = useState(!methods.totp && methods.recovery)
  const [remember, setRemember] = useState(true)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const keep = mode === 'login' && remember

  const withKey = async () => {
    setErr(''); setBusy(true)
    try {
      const me = await passkeyLogin(challenge.challenge, keep)
      if (me) await onDone(me)
    } catch (e) {
      const ae = e as ApiError
      setErr(ae.status === 401 ? t('Clé d’accès non reconnue pour ce compte.') : ae.status === 429 ? t('Trop d’essais : patiente quelques minutes.') : ae.message)
    } finally { setBusy(false) }
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try { await onDone(await codeLogin(challenge.challenge, code.replaceAll(/\s/g, ''), recovery, keep)) }
    catch (e) { setErr(codeError(e)) }
    finally { setBusy(false) }
  }

  if (!canKey && !hasCode) {
    return (
      <div className="col" style={{ gap: 14 }}>
        {mode === 'login' && <h1>{t('Clé d’accès requise')}</h1>}
        <Msg>{t('Ce compte se vérifie avec une clé d’accès, que ce navigateur ne sait pas utiliser. Ouvre Chapote dans un navigateur récent (Chrome, Safari, Edge, Firefox).')}</Msg>
        {onBack && <button type="button" className="btn btn-ghost" onClick={onBack}>← {backLabel || t('Changer de compte')}</button>}
      </div>
    )
  }
  const intro = !useCode ? t('Confirme avec ta clé d’accès : empreinte, visage ou code de ton appareil.')
    : recovery ? t('Saisis un de tes codes de secours.') : t('Saisis le code à 6 chiffres de ton application d’authentification.')
  return (
    <form className="col" style={{ gap: mode === 'login' ? 18 : 14 }} onSubmit={submit}>
      <div className="col" style={{ gap: 6 }}>
        {mode === 'login' && <h1>{t('Vérification')}</h1>}
        <p className="muted" style={{ margin: 0 }}>{intro}</p>
      </div>
      {!useCode ? (
        <button type="button" className="btn btn-primary btn-lg btn-block" disabled={busy} onClick={withKey} autoFocus>
          <Icon name="shield" />{busy ? t('Vérification…') : t('Utiliser ma clé d’accès')}
        </button>
      ) : (
        <label className="field">{recovery ? t('Code de secours') : t('Code')}
          <input key={recovery ? 'recovery' : 'totp'} className={`input${recovery ? '' : ' otp'}`} value={code} onChange={e => setCode(e.target.value)} autoFocus required
                 inputMode={recovery ? 'text' : 'numeric'} autoComplete="one-time-code" maxLength={recovery ? 32 : 7}
                 pattern={recovery ? undefined : '[0-9 ]{6,7}'} />
        </label>
      )}
      {mode === 'login' && (
        <label className="check">
          <input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} />
          <span>{t('C’est mon appareil : ne plus demander pendant 14 jours')}</span>
        </label>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {useCode && <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? t('Vérification…') : t('Valider')}</button>}
      <div className="col" style={{ gap: 4 }}>
        {useCode && canKey && <button type="button" className="btn btn-ghost" onClick={() => { setUseCode(false); setErr('') }}>{t('Utiliser ma clé d’accès')}</button>}
        {!useCode && hasCode && <button type="button" className="btn btn-ghost" onClick={() => { setUseCode(true); setErr('') }}>{t('Saisir un code à la place')}</button>}
        {useCode && methods.totp && methods.recovery && (
          <button type="button" className="btn btn-ghost" onClick={() => { setRecovery(r => !r); setCode(''); setErr('') }}>
            {recovery ? t('Utiliser le code de l’application') : t('Utiliser un code de secours')}
          </button>
        )}
        {onBack && <button type="button" className="btn btn-ghost small" onClick={onBack}>← {backLabel || t('Changer de compte')}</button>}
      </div>
    </form>
  )
}
