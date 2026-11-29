// Pièces communes des pages d'administration : l'accès (superadmin, re-vérification), l'en-tête et la bulle
// « Enregistré ». Toute lecture ou écriture passe par `useAdmin()` : si l'API répond 403 `twofa_session_required`
// (session ouverte par un appareil de confiance, sans second facteur), la fenêtre de re-vérification s'ouvre, puis
// l'appel est rejoué. Une seule fenêtre à la fois, même si plusieurs appels la demandent.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError } from '../../api'
import { startStepUp, stepUpCode, stepUpPasskeyBegin, stepUpPasskeyComplete, type StepUpChallenge } from '../../api/admin'
import { Icon, Msg, Sheet } from '../../components/ui'
import { t } from '../../i18n'
import { getAssertion, passkeySupported } from './webauthn'
import '../../admin.css'

type Run = <T>(fn: () => Promise<T>) => Promise<T>
const Ctx = createContext<Run>(fn => fn())
/** Appel de l'API d'administration, avec re-vérification si l'API la demande. */
export const useAdmin = () => useContext(Ctx)

const needsStepUp = (e: unknown) => e instanceof ApiError && e.status === 403 && e.message === 'twofa_session_required'
export const needsSetup = (e: unknown) => e instanceof ApiError && e.message === 'twofa_setup_required'

/** Message d'une erreur de l'administration, en clair. */
export function errorText(e: unknown): string {
  if (needsSetup(e)) return t('L’administration demande la vérification en deux étapes : activez-la dans Réglages → Sécurité et connexion.')
  return (e as Error)?.message || t('Erreur')
}

export function AdminGate({ children }: { children: ReactNode }) {
  const [asking, setAsking] = useState(false)
  const waiting = useRef<{ promise: Promise<void>; done: () => void; fail: (e: Error) => void } | null>(null)
  const ask = () => {
    if (!waiting.current) {
      let done!: () => void, fail!: (e: Error) => void
      const promise = new Promise<void>((res, rej) => { done = res; fail = rej })
      waiting.current = { promise, done, fail }
      setAsking(true)
    }
    return waiting.current.promise
  }
  const finish = (err?: Error) => {
    const w = waiting.current
    waiting.current = null
    setAsking(false)
    if (err) w?.fail(err); else w?.done()
  }
  const run = useCallback<Run>(async fn => {
    try { return await fn() } catch (e) {
      if (!needsStepUp(e)) throw e
      await ask()
      return await fn()
    }
  }, [])
  return (
    <Ctx.Provider value={run}>
      {children}
      {asking && <StepUp onDone={() => finish()} onCancel={() => finish(new Error(t('Vérification annulée.')))} />}
    </Ctx.Provider>
  )
}

/** Re-vérification : code de l'application, code de secours ou clé d'accès (POST /api/auth/2fa/step-up). */
function StepUp({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [ch, setCh] = useState<StepUpChallenge | null>(null)
  const [recovery, setRecovery] = useState(false)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    let alive = true
    startStepUp().then(c => { if (alive) { setCh(c); setRecovery(!c.methods.totp && c.methods.recovery) } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [])
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!ch) return
    setBusy(true); setErr('')
    try { await stepUpCode(ch.challenge, code.replace(/\s/g, ''), recovery); onDone() }
    catch (e) { setErr((e as ApiError).status === 401 ? t('Code incorrect ou expiré.') : (e as Error).message) }
    finally { setBusy(false) }
  }
  const passkey = async () => {
    if (!ch) return
    setBusy(true); setErr('')
    try {
      const { options } = await stepUpPasskeyBegin(ch.challenge)
      await stepUpPasskeyComplete(ch.challenge, await getAssertion(options))
      onDone()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t('Clé d’accès non utilisée. Réessayez ou saisissez un code.'))
    } finally { setBusy(false) }
  }
  const usePasskey = !!ch?.methods.passkey && passkeySupported()
  return (
    <Sheet title={t('Vérifiez que c’est bien vous')} onClose={onCancel} labelledBy="stepup-title">
      <form className="col" style={{ gap: 14 }} onSubmit={submit}>
        <p className="small muted" style={{ margin: 0 }}>{t('L’administration demande votre second facteur, même sur un appareil de confiance.')}</p>
        {err && <Msg kind="err">{err}</Msg>}
        {usePasskey && (
          <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={passkey}><Icon name="shield" />{t('Utiliser une clé d’accès')}</button>
        )}
        {ch && (ch.methods.totp || ch.methods.recovery) && <>
          <label className="field">{recovery ? t('Code de secours') : t('Code de l’application d’authentification')}
            <input className={`input${recovery ? '' : ' otp'}`} value={code} onChange={e => setCode(e.target.value)} autoFocus={!usePasskey} required
                   inputMode={recovery ? 'text' : 'numeric'} autoComplete="one-time-code" maxLength={recovery ? 32 : 7}
                   pattern={recovery ? undefined : '[0-9 ]{6,7}'} />
          </label>
          <button className={`btn btn-block${usePasskey ? '' : ' btn-primary'}`} disabled={busy || !code.trim()}>{busy ? t('Vérification…') : t('Valider')}</button>
          {ch.methods.totp && ch.methods.recovery && (
            <button type="button" className="btn btn-ghost" onClick={() => { setRecovery(r => !r); setCode('') }}>
              {recovery ? t('Utiliser le code de l’application') : t('Utiliser un code de secours')}
            </button>
          )}
        </>}
      </form>
    </Sheet>
  )
}

/** En-tête d'une page d'administration (sur téléphone, le titre est déjà dans la barre du haut). */
export function AdminHead({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="page-head"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</div>
}

/** Lien de retour vers le tableau de bord, sur ordinateur (sur téléphone : la flèche de la barre du haut). */
export function BackToAdmin() {
  return <Link to="/admin" className="small only-desktop row-nw" style={{ gap: 4 }}><Icon name="left" size={16} />{t('Administration')}</Link>
}
