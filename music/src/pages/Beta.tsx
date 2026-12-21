import { useEffect, useState, type FormEvent } from 'react'
import { getBeta, joinBeta, leaveBeta, type BetaPlatform, type BetaView } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { useLandingText } from '../landing-text'
import { Center } from '../components/ui'
import { AuthForm } from './Account'

const TESTFLIGHT = 'https://testflight.apple.com/join/BtSnHKxk'

export default function BetaPage() {
  const { t, lang } = useI18n()
  const L = useLandingText()
  const { me, ready } = useAuth()
  const [view, setView] = useState<BetaView | null>(null)
  const [editing, setEditing] = useState(false)
  const [platform, setPlatform] = useState<BetaPlatform | null>(null)
  const [playEmail, setPlayEmail] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [err, setErr] = useState('')
  const [left, setLeft] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!me) { setView(null); return }
    getBeta().then(v => {
      setView(v)
      setPlatform(v.signup?.platform ?? null)
      setPlayEmail(v.signup?.play_email ?? v.suggested_play_email ?? '')
      setConfirmed(!!v.signup?.play_email)
    }).catch(() => setErr(t.errNetwork))
  }, [me]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Center>{t.loading}</Center>
  if (!me) return <AuthForm title={L.betaH1} hint={L.betaSignIn} />
  if (!view) return <Center>{err || t.loading}</Center>

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (platform === 'android' && !confirmed) { setErr(L.betaNeedConfirm); return }
    setErr(''); setBusy(true)
    try {
      setView(await joinBeta({ platform: platform!, play_email: platform === 'android' ? playEmail.trim() : null, lang }))
      setEditing(false); setLeft(false)
    } catch { setErr(t.errGeneric) }
    finally { setBusy(false) }
  }
  const leave = async () => {
    setBusy(true)
    try { setView(await leaveBeta()); setLeft(true); setPlatform(null); setConfirmed(false) }
    catch { setErr(t.errGeneric) }
    finally { setBusy(false) }
  }

  const s = view.signup
  if (s && !editing) {
    const group = s.platform === 'android' ? view.group_url : null
    const invited = !!group || (s.status === 'invited' && s.platform === 'android')
    return (
      <main className="beta-page">
        <p className="eyebrow">{L.betaEyebrow}</p>
        <div className="beta-done">
          <h1>{invited ? L.betaInvitedH : L.betaDoneH}</h1>
          <p>{group ? L.betaGroupP(s.play_email!) : invited ? L.betaInvitedP(s.play_email!) : s.platform === 'android' ? L.betaDoneAndroid(s.play_email!) : L.betaDoneIos}</p>
          {group && <a className="btn block" href={group} target="_blank" rel="noreferrer">{L.betaJoinGroup}</a>}
          {invited && <a className="btn block" href={view.play_url} target="_blank" rel="noreferrer">{group ? L.betaInstallThen : L.betaInstall}</a>}
          {s.platform === 'ios' && (
            <>
              <section className="beta-steps" aria-labelledby="beta-steps-h">
                <h2 id="beta-steps-h">{L.betaIosStepsH}</h2>
                <ol>{L.betaIosSteps.map(step => <li key={step}>{step}</li>)}</ol>
              </section>
              <a className="btn block" href={TESTFLIGHT} target="_blank" rel="noreferrer">{L.betaTestflight}</a>
            </>
          )}
        </div>
        <div className="beta-actions">
          <button type="button" className="linkish" onClick={() => setEditing(true)}>{L.betaChange}</button>
          <button type="button" className="linkish danger" onClick={leave} disabled={busy}>{L.betaLeave}</button>
        </div>
        {err && <div className="msg err" role="alert">{err}</div>}
      </main>
    )
  }

  const suggested = !!view.suggested_play_email && playEmail.trim().toLowerCase() === view.suggested_play_email
  return (
    <main className="beta-page">
      <p className="eyebrow">{L.betaEyebrow}</p>
      <h1>{L.betaH1}</h1>
      <p className="muted">{L.betaLead}</p>
      {left && <div className="msg ok" role="status">{L.betaLeft}</div>}
      <form className="auth-form" onSubmit={submit}>
        <fieldset className="beta-platforms">
          <legend className="field-label">{L.betaPhone}</legend>
          {(['android', 'ios'] as const).map(p => (
            <label key={p} className="beta-choice">
              <input type="radio" name="platform" value={p} checked={platform === p} onChange={() => { setPlatform(p); setErr('') }} required />
              <span>{p === 'android' ? L.android : L.iphone}</span>
            </label>
          ))}
        </fieldset>
        {platform === 'android' && (
          <>
            <label><span className="field-label">{L.betaPlayEmail}</span>
              <input className="field" type="email" required value={playEmail} autoComplete="email" inputMode="email"
                     autoCapitalize="none" spellCheck={false} onChange={e => { setPlayEmail(e.target.value); setConfirmed(false) }} />
              <span className="field-hint">{suggested ? L.betaPlayPrefilled : L.betaPlayHint}</span></label>
            <label className="consent">
              <input type="checkbox" checked={confirmed} onChange={e => { setConfirmed(e.target.checked); setErr('') }} />
              <span>{L.betaPlayConfirm}</span>
            </label>
          </>
        )}
        {platform === 'ios' && <p className="muted beta-note">{L.betaIosNote}</p>}
        {err && <div className="msg err" role="alert">{err}</div>}
        <button className="btn block" type="submit" disabled={busy || !platform}>{busy ? '…' : s ? L.betaSave : L.betaSend}</button>
      </form>
    </main>
  )
}
