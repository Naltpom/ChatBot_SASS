// Réglages → Sécurité et connexion. VERSION PROVISOIRE de la refonte : reprend tel quel ce qui existait
// (double authentification, codes de secours, clés d'accès, appareils où l'app est connectée) dans la nouvelle
// rubrique. Le chantier « Sécurité » la remplace (niveau de protection, méthodes, appareils et navigateurs).
import { useEffect, useState, type FormEvent } from 'react'
import { useLocation } from 'react-router-dom'
import {
  get2fa, getDevices, getPasskeys, regenerateCodes, removeDevice, removePasskey, totpDisable, totpEnable, totpSetup,
  type Device, type Passkey, type TwoFAStatus,
} from '../../api'
import { Icon, Msg } from '../../components/ui'
import { fmtAgo } from '../../format'
import { t } from '../../i18n'
import { SetHead } from './shared'

type Note = { kind: 'ok' | 'err'; text: string } | null

function Codes({ codes }: { codes: string[] }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="card col" style={{ gap: 8, background: 'var(--info-bg)' }} role="status">
      <strong>{t('Codes de secours : notez-les maintenant')}</strong>
      <p className="small" style={{ margin: 0 }}>{t('Chaque code sert une fois, si vous n’avez plus votre application d’authentification. Ils ne seront plus affichés.')}</p>
      <div className="codes">{codes.map(c => <code key={c}>{c}</code>)}</div>
      <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }}
              onClick={() => navigator.clipboard?.writeText(codes.join('\n')).then(() => setCopied(true)).catch(() => {})}>
        <Icon name="check" size={16} />{copied ? t('Copiés') : t('Copier les codes')}
      </button>
    </div>
  )
}

export default function Security() {
  const { hash } = useLocation()
  const [note, setNote] = useState<Note>(null)
  const [tf, setTf] = useState<TwoFAStatus | null>(null)
  const [keys, setKeys] = useState<Passkey[]>([])
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null)
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)
  const [busy, setBusy] = useState(false)

  const load = () => { get2fa().then(setTf).catch(() => setTf(null)); getPasskeys().then(setKeys).catch(() => setKeys([])) }
  useEffect(() => { load(); getDevices().then(setDevices).catch(() => setDevices(null)) }, [])
  useEffect(() => { if (hash) setTimeout(() => document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' }), 50) }, [hash])

  const run = async (fn: () => Promise<string | void>) => {
    setNote(null); setBusy(true)
    try { const msg = await fn(); if (msg) setNote({ kind: 'ok', text: msg }) }
    catch (e) { setNote({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(false) }
  }
  const startTotp = () => run(async () => { setSetup(await totpSetup()); setCode('') })
  const enable = (e: FormEvent) => { e.preventDefault(); run(async () => { const r = await totpEnable(code.trim()); setCodes(r.recovery_codes); setSetup(null); setCode(''); load(); return t('Double authentification activée.') }) }
  const disable = () => run(async () => { await totpDisable(code.trim()); setCode(''); load(); return t('Double authentification désactivée.') })
  const regen = () => run(async () => { const r = await regenerateCodes(code.trim()); setCodes(r.recovery_codes); setCode(''); load() })
  const dropKey = (k: Passkey) => { if (window.confirm(t('Retirer la clé « {name} » ?', { name: k.name || t('Clé d’accès') }))) run(async () => { await removePasskey(k.id); load(); return t('Clé retirée.') }) }
  const disconnect = (d: Device) => {
    if (!window.confirm(t('Déconnecter « {name} » ? L’app y demandera de se reconnecter.', { name: d.name || t('Appareil') }))) return
    run(async () => { await removeDevice(d.id); setDevices(x => (x || []).filter(y => y.id !== d.id)); return t('Appareil déconnecté.') })
  }

  return (
    <>
      <SetHead title={t('Sécurité et connexion')} />
      {note && <Msg kind={note.kind}>{note.text}</Msg>}
      {codes && <Codes codes={codes} />}

      <section id="2fa" className="card col set-card" aria-labelledby="t-2fa">
        <h2 id="t-2fa">{t('Double authentification')}</h2>
        {!tf ? <p className="small muted" style={{ margin: 0 }}>—</p> : tf.totp_enabled ? (
          <>
            <p className="small" style={{ margin: 0 }}><span className="status-ok strong">{t('Activée')}</span> · {tf.recovery_remaining > 1 ? t('{n} codes de secours restants.', { n: tf.recovery_remaining }) : t('{n} code de secours restant.', { n: tf.recovery_remaining })}</p>
            <label className="field">{t('Code de l’application d’authentification')}
              <input className="input" inputMode="numeric" autoComplete="one-time-code" value={code} maxLength={8} onChange={e => setCode(e.target.value)} placeholder="123456" /></label>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn" disabled={busy || !code.trim()} onClick={regen}>{t('Nouveaux codes de secours')}</button>
              {!tf.required && <button type="button" className="btn btn-danger" disabled={busy || !code.trim()} onClick={disable}>{t('Désactiver')}</button>}
            </div>
          </>
        ) : setup ? (
          <form className="col" style={{ gap: 10 }} onSubmit={enable}>
            <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
              <li>{t('Dans votre application d’authentification (Google Authenticator, 1Password…), ajoutez un compte avec cette clé :')}</li>
            </ol>
            <code className="secret">{setup.secret}</code>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn btn-sm" onClick={() => navigator.clipboard?.writeText(setup.secret)}>{t('Copier la clé')}</button>
              <a className="btn btn-sm" href={setup.otpauth_uri}><Icon name="external" size={16} />{t('Ouvrir l’application')}</a>
            </div>
            <label className="field">{t('2. Code affiché par l’application')}
              <input className="input" inputMode="numeric" autoComplete="one-time-code" value={code} maxLength={8} onChange={e => setCode(e.target.value)} placeholder="123456" autoFocus /></label>
            <div className="row" style={{ gap: 8 }}>
              <button className="btn btn-primary" disabled={busy || code.trim().length < 6}>{t('Activer')}</button>
              <button type="button" className="btn btn-ghost" onClick={() => setSetup(null)}>{t('Annuler')}</button>
            </div>
          </form>
        ) : (
          <>
            <p className="small muted" style={{ margin: 0 }}>{t('Un code de votre téléphone en plus du mot de passe, à chaque connexion.')}</p>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={startTotp}>{t('Activer la double authentification')}</button>
          </>
        )}
        {keys.length > 0 && (
          <div className="col" style={{ gap: 6 }}>
            <span className="small strong">{t('Clés d’accès')}</span>
            <ul className="list">{keys.map(k => (
              <li key={k.id}>
                <span className="grow col" style={{ gap: 0 }}><span>{k.name || t('Clé d’accès')}</span>
                  <span className="tiny muted">{k.last_used_at ? t('Utilisée {ago}', { ago: fmtAgo(k.last_used_at) }) : t('Jamais utilisée')}</span></span>
                <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => dropKey(k)}>{t('Retirer')}</button>
              </li>
            ))}</ul>
          </div>
        )}
      </section>

      <section className="card col set-card" aria-labelledby="t-dev">
        <h2 id="t-dev">{t('Appareils connectés')} · {devices?.length ?? '—'}</h2>
        {devices == null ? <p className="small muted" style={{ margin: 0 }}>—</p>
          : devices.length === 0 ? <p className="small muted" style={{ margin: 0 }}>{t('Aucun téléphone : l’app Chapote CM est sur le Play Store.')}</p>
          : <ul className="list">{devices.map(d => (
            <li key={d.id}>
              <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
                <span className="ellipsis">{d.name || t('Appareil')}{d.push ? ` · ${t('notifications')}` : ''}</span>
                <span className="tiny muted">{d.last_used_at ? t('Utilisé {ago}', { ago: fmtAgo(d.last_used_at) }) : ''}</span>
              </span>
              <button type="button" className="btn btn-sm btn-ghost btn-danger" onClick={() => disconnect(d)}>{t('Déconnecter')}</button>
            </li>
          ))}</ul>}
      </section>
    </>
  )
}
