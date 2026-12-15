// Second facteur (voir stepup-logic.ts) : code de l'application d'authentification, clé d'accès ou code de secours.
// Sans `login`, re-vérification d'un administrateur : la session courante devient vérifiée. Avec `login`, le défi
// rendu par une connexion (mot de passe, Google) : sa validation ouvre la session. Puis `onDone`.
import { useEffect, useState, type FormEvent } from 'react'
import { ApiError, stepUp, stepUpCode, stepUpPasskey, type StepUpChallenge } from '../api'
import { useI18n } from '../i18n'
import { cleanCode, codeReady } from '../stepup-logic'
import { passkeysSupported } from '../webauthn'
import { Modal } from './ui'

export function StepUpDialog({ open, onDone, onClose, text, login }: {
  open: boolean; onDone: () => void; onClose: () => void; text?: string; login?: StepUpChallenge
}) {
  const { t } = useI18n()
  const [challenge, setChallenge] = useState<StepUpChallenge | null>(null)
  const [code, setCode] = useState('')
  const [recovery, setRecovery] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) return
    let alive = true
    setChallenge(null); setCode(''); setRecovery(false); setErr('')
    const pending = login ? Promise.resolve(login) : stepUp()
    pending.then(c => { if (alive) { setChallenge(c); setRecovery(!c.methods.totp && !(c.methods.passkey && passkeysSupported())) } })
      .catch(() => { if (alive) setErr(t.errGeneric) })
    return () => { alive = false }
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps

  const fail = (e: unknown) => {
    const s = (e as ApiError)?.status
    setErr(s === 429 ? t.stepUpTooMany : s === 400 || s === 401 ? t.stepUpBadCode : t.errGeneric)
  }
  const run = async (fn: () => Promise<boolean>) => {
    setErr(''); setBusy(true)
    try { if (await fn()) onDone() }
    catch (e) { fail(e) }
    finally { setBusy(false) }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!challenge || !codeReady(code, recovery)) return
    run(async () => { await stepUpCode(challenge.challenge, cleanCode(code, recovery), recovery); return true })
  }
  // Clé d'accès utilisable dans ce navigateur (sinon, ni bouton ni lien qui y ramène).
  const passkeyOk = !!challenge?.methods.passkey && passkeysSupported()
  const canPasskey = passkeyOk && !recovery

  return (
    <Modal open={open} title={t.stepUpTitle} onClose={onClose}>
      <p>{text || t.stepUpText}</p>
      {!challenge && !err && <p>{t.loading}</p>}
      {challenge && (
        <>
          {canPasskey && (
            <>
              <button type="button" className="btn ghost block" disabled={busy}
                      onClick={() => run(() => stepUpPasskey(challenge.challenge))}>{t.stepUpPasskey}</button>
              {challenge.methods.totp && <div className="or"><span>{t.stepUpOr}</span></div>}
            </>
          )}
          {(challenge.methods.totp || recovery) && (
            <form onSubmit={submit} className="auth-form">
              <label><span className="field-label">{recovery ? t.stepUpRecovery : t.stepUpCode}</span>
                <input className="field" value={code} onChange={e => setCode(e.target.value)} autoFocus
                       inputMode={recovery ? 'text' : 'numeric'} autoComplete="one-time-code"
                       placeholder={recovery ? 'abcde-fghij' : '123456'} aria-invalid={err ? true : undefined} /></label>
              <button className="btn block" type="submit" disabled={busy || !codeReady(code, recovery)}>
                {busy ? '…' : t.stepUpConfirm}</button>
            </form>
          )}
          {challenge.methods.recovery && (challenge.methods.totp || passkeyOk) && (
            <p className="switch">
              <button type="button" className="linkish" onClick={() => { setRecovery(r => !r); setCode(''); setErr('') }}>
                {recovery ? (challenge.methods.totp ? t.stepUpUseCode : t.stepUpPasskey) : t.stepUpUseRecovery}
              </button>
            </p>
          )}
        </>
      )}
      {err && <div className="msg err" role="alert">{err}</div>}
    </Modal>
  )
}
