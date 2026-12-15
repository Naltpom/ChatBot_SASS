// Réglages → Sécurité et connexion (même structure que l'app) :
// - sans vérification en deux étapes : une proposition, une phrase pour dire pourquoi, deux façons de l'activer ;
// - Appareils connectés (#appareils, où mène l'alerte « Nouvelle connexion ») : cet appareil d'abord, puis les
//   autres ; déconnecter un appareil, ou tous les autres d'un coup ;
// - Vérification en deux étapes : clés d'accès (ajout par le navigateur : Windows Hello, Touch ID, téléphone),
//   application d'authentification (QR code à scanner, ou la clé en texte), codes de secours (affichés une fois) ;
// - Appareils de confiance (« C'est mon appareil » coché à la connexion : la vérification n'y est redemandée que
//   toutes les 2 semaines), s'il y en a ;
// - Mot de passe : dans Mon compte (lien) ; un compte Apple n'en a pas, une phrase le dit.
// Ajouter une méthode depuis une session ouverte par un appareil de confiance demande de re-vérifier (StepUp).
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  addPasskey, get2fa, getSessions, regenerateCodes, regenerateCodesWithPasskey, removePasskey, revokeOtherSessions,
  revokeSession, revokeTrusted, totpDisable, totpEnable, totpSetup,
  type Passkey, type SessionRow, type TrustedRow, type TwoFAStatus,
} from './security-api'
import { stepUpCancelled, useStepUp } from './StepUp'
import { Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { passwordSection } from '../../../core/socle/sso.ts'
import { fmtAgo } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { qrMatrix, qrPath } from '../../../lib/qr'
import { appLabel, shownCount } from '../../../lib/security-logic'
import { useSession } from '../../../lib/session'
import { deviceName, passkeysSupported } from '../../../lib/webauthn'
import { SetHead } from './shared'

type Note = { kind: 'ok' | 'err'; text: string } | null
type Setup = { secret: string; otpauth_uri: string }

function Qr({ text }: { text: string }) {
  const { d, size } = qrPath(qrMatrix(text), 3)
  return (
    <svg className="sec-qr" viewBox={`0 0 ${size} ${size}`} role="img" aria-label={t('QR code à scanner avec l’application d’authentification')} shapeRendering="crispEdges">
      <rect width={size} height={size} fill="#fff" /><path d={d} fill="#000" />
    </svg>
  )
}

function Codes({ codes, onClose }: { codes: string[]; onClose: () => void }) {
  const [copied, setCopied] = useState(false)
  return (
    <Sheet title={t('Vos codes de secours')} onClose={onClose} labelledBy="codes-title">
      <div className="col" style={{ gap: 12 }}>
        <p className="small" style={{ margin: 0 }}>{t('Si vous n’avez plus votre clé d’accès ni votre téléphone, un de ces codes vous laisse entrer, une seule fois chacun. Gardez-les en lieu sûr (gestionnaire de mots de passe, papier) : ils ne seront plus affichés.')}</p>
        <div className="codes">{codes.map(c => <code key={c}>{c}</code>)}</div>
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn" onClick={() => navigator.clipboard?.writeText(codes.join('\n')).then(() => setCopied(true)).catch(() => {})}>
            <Icon name="check" size={16} />{copied ? t('Copiés') : t('Copier les codes')}
          </button>
          <button type="button" className="btn btn-primary" onClick={onClose}>{t('Je les ai notés')}</button>
        </div>
      </div>
    </Sheet>
  )
}

/** Fenêtre qui demande le code de l'application (désactiver, nouveaux codes de secours). */
function CodeSheet({ title, intro, action, danger, onSubmit, onClose }:
  { title: string; intro: string; action: string; danger?: boolean; onSubmit: (code: string) => Promise<void>; onClose: () => void }) {
  const [code, setCode] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try { await onSubmit(code.replaceAll(/\s/g, '')) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={title} onClose={onClose} labelledBy="code-title">
      <form className="col" style={{ gap: 12 }} onSubmit={submit}>
        <p className="small" style={{ margin: 0 }}>{intro}</p>
        <label className="field">{t('Code de l’application d’authentification')}
          <input className="input otp" inputMode="numeric" autoComplete="one-time-code" value={code} maxLength={8} autoFocus
                 onChange={e => setCode(e.target.value)} />
        </label>
        {err && <Msg kind="err">{err}</Msg>}
        <button className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} disabled={busy || code.replaceAll(/\s/g, '').length < 6}>{action}</button>
      </form>
    </Sheet>
  )
}

export default function Security() {
  const { me, signOut } = useSession()
  const { hash } = useLocation()
  const { guard, dialog } = useStepUp()
  const [note, setNote] = useState<Note>(null)
  // Le message s'affiche en haut de la page : ramené à l'écran (action lancée plus bas, sur un téléphone surtout).
  const noteRef = useRef<HTMLDivElement>(null)
  useEffect(() => { if (note) noteRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [note])
  const [tf, setTf] = useState<TwoFAStatus | null>(null)
  const [devs, setDevs] = useState<{ sessions: SessionRow[]; trusted_devices: TrustedRow[] } | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [setup, setSetup] = useState<Setup | null>(null)
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)
  const [ask, setAsk] = useState<'disable' | 'regen' | null>(null)
  const [all, setAll] = useState(false)
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)
  const keysOk = passkeysSupported()
  // Sur un téléphone, le QR code ne se scanne pas : le lien ouvre l'application d'authentification.
  const phone = /Android|iPhone|iPad/.test(navigator.userAgent)

  const load2fa = () => get2fa().then(setTf).catch(e => setLoadErr((e as Error).message))
  const loadDevs = () => getSessions().then(setDevs).catch(e => setLoadErr((e as Error).message))
  useEffect(() => { load2fa(); loadDevs() }, [])
  // Lien de l'alerte « Nouvelle connexion » (#appareils) ou d'une ancienne ancre : la bonne partie de la page.
  useEffect(() => {
    if (!hash || !devs) return
    const id = hash.slice(1) === '2fa' ? 'verification' : hash.slice(1)
    if (id) setTimeout(() => document.querySelector('#' + CSS.escape(id))?.scrollIntoView({ block: 'start', behavior: 'smooth' }), 50)
  }, [hash, !devs]) // eslint-disable-line react-hooks/exhaustive-deps -- devs compte par sa présence (!devs) : défile une fois la liste chargée, pas à chaque relecture

  /** Action avec re-vérification si l'API la demande ; message d'erreur sinon (annulation : rien). */
  const run = async (fn: () => Promise<unknown>) => {
    setNote(null); setBusy(true)
    try { const msg = await guard(fn); if (typeof msg === 'string' && msg) setNote({ kind: 'ok', text: msg }) }
    catch (e) { if (!stepUpCancelled(e)) setNote({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(false) }
  }

  // ---- Vérification en deux étapes
  const newKey = () => run(async () => {
    let r: Awaited<ReturnType<typeof addPasskey>>
    try { r = await addPasskey(deviceName(navigator.userAgent) || t('Clé d’accès')) }
    catch (e) {
      // Le navigateur a déjà une clé de ce compte (liste d'exclusion envoyée par l'API).
      if ((e as DOMException)?.name === 'InvalidStateError') throw new Error(t('Cet appareil a déjà une clé d’accès pour ce compte.'), { cause: e })
      throw e
    }
    if (!r) return
    await load2fa()
    if (r.recovery_codes?.length) setCodes(r.recovery_codes)
    return t('Clé d’accès « {name} » ajoutée.', { name: r.name })
  })
  const dropKey = async (k: Passkey) => {
    const last = tf && !tf.totp_enabled && tf.passkeys.length === 1
    if (!await confirmDialog({
      message: last ? t('Retirer « {name} » ? C’est votre seule méthode : la vérification en deux étapes sera désactivée.', { name: k.name || t('Clé d’accès') })
        : t('Retirer la clé « {name} » ?', { name: k.name || t('Clé d’accès') }),
      confirmLabel: t('Retirer'), danger: true,
    })) return
    run(async () => { await removePasskey(k.id); await load2fa(); return t('Clé retirée.') })
  }
  const startTotp = () => run(async () => { setSetup(await totpSetup()); setCode(''); setCopied(false) })
  const enableTotp = (e: FormEvent) => {
    e.preventDefault()
    run(async () => {
      const r = await totpEnable(code.replaceAll(/\s/g, ''))
      setSetup(null); setCode(''); await load2fa()
      // Codes déjà créés avec une clé d'accès : ceux-ci les remplacent.
      setCodes(r.recovery_codes)
      return t('Application d’authentification activée.')
    })
  }
  const disableTotp = async (c: string) => {
    await totpDisable(c); setAsk(null); await load2fa()
    setNote({ kind: 'ok', text: t('Application d’authentification désactivée.') })
  }
  const regenWithCode = async (c: string) => { const r = await regenerateCodes(c); setAsk(null); setCodes(r.recovery_codes); load2fa() }
  const regen = () => {
    if (tf?.totp_enabled) { setAsk('regen'); return }
    run(async () => { const r = await regenerateCodesWithPasskey(); if (r) { setCodes(r); await load2fa() } })
  }

  // ---- Appareils
  const revoke = async (s: SessionRow) => {
    // Cet appareil : « Se déconnecter », sans question (rien n'est perdu, comme le menu du compte).
    if (s.current) { signOut(); return }
    if (!await confirmDialog({ message: t('Déconnecter « {name} » ? Il faudra s’y reconnecter.', { name: s.label }), confirmLabel: t('Déconnecter'), danger: true })) return
    run(async () => {
      const r = await revokeSession(s)
      if (r.current) { await signOut(); return }
      await loadDevs()
      return t('Appareil déconnecté.')
    })
  }
  const revokeOthers = async () => {
    if (!await confirmDialog({ message: t('Déconnecter tous les autres appareils ? Celui-ci reste connecté.'), confirmLabel: t('Déconnecter les autres'), danger: true })) return
    run(async () => {
      const r = await revokeOtherSessions()
      await loadDevs()
      return r.signed_out > 1 ? t('{n} appareils déconnectés.', { n: r.signed_out }) : t('Les autres appareils sont déconnectés.')
    })
  }
  const dropTrust = (d: TrustedRow) => run(async () => { await revokeTrusted(d.id); await loadDevs(); return t('Ce navigateur redemandera la vérification à la prochaine connexion.') })

  const sessions = devs?.sessions || []
  const others = sessions.filter(s => !s.current).length
  const shown = sessions.slice(0, shownCount(sessions.length, all))
  const trusted = devs?.trusted_devices || []
  const enabled = !!tf?.enabled
  const pwSection = passwordSection(me?.auth_source)
  const google = pwSection === 'google'
  const until = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long' }) : '')

  const totpSetupForm = setup && (
    <form className="col sec-setup" style={{ gap: 12 }} onSubmit={enableTotp}>
      <div className="sec-setup-grid">
        <Qr text={setup.otpauth_uri} />
        <div className="col" style={{ gap: 8, minWidth: 0 }}>
          <p className="small" style={{ margin: 0 }}>{t('1. Dans votre application d’authentification (Google Authenticator, Microsoft Authenticator, 1Password…), ajoutez un compte : scannez ce QR code, ou saisissez cette clé.')}</p>
          <code className="secret">{setup.secret.replaceAll(/(.{4})/g, '$1 ').trim()}</code>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={() => navigator.clipboard?.writeText(setup.secret).then(() => setCopied(true)).catch(() => {})}>
              {copied ? t('Clé copiée') : t('Copier la clé')}
            </button>
            {phone && <a className="btn btn-sm" href={setup.otpauth_uri}><Icon name="external" size={16} />{t('Ouvrir l’application')}</a>}
          </div>
        </div>
      </div>
      <label className="field">{t('2. Code à 6 chiffres affiché par l’application')}
        <input className="input otp" inputMode="numeric" autoComplete="one-time-code" value={code} maxLength={8} onChange={e => setCode(e.target.value)} placeholder="123456" />
      </label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn btn-primary" disabled={busy || code.replaceAll(/\s/g, '').length < 6}>{t('Activer')}</button>
        <button type="button" className="btn btn-ghost" onClick={() => { setSetup(null); setCode('') }}>{t('Annuler')}</button>
      </div>
    </form>
  )

  const verification = !tf ? null : !enabled ? (
    <section id="verification" className="card col set-card sec-offer" aria-labelledby="t-2fa">
      <h2 id="t-2fa">{t('Vérification en deux étapes')}</h2>
      <div className="row" style={{ gap: 12, alignItems: 'flex-start', flexWrap: 'nowrap' }}>
        <span className="sec-offer-ico"><Icon name="shield" size={22} /></span>
        <div className="col" style={{ gap: 4 }}>
          <strong>{t('Protégez votre compte')}</strong>
          <p className="small" style={{ margin: 0 }}>{t('Chapote peut publier sur vos réseaux : avec une deuxième étape, quelqu’un qui connaît votre mot de passe ne peut pas entrer.')}</p>
        </div>
      </div>
      {setup ? totpSetupForm : (
        <div className="col" style={{ gap: 8, marginTop: 6 }}>
          {keysOk && (
            <>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={newKey}><Icon name="shield" size={16} />{t('Ajouter une clé d’accès')}</button>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Votre empreinte, votre visage ou Windows Hello : rien à retenir, et elle sert aussi à vous connecter sans mot de passe.')}</p>
            </>
          )}
          <button type="button" className={`btn${keysOk ? '' : ' btn-primary'}`} disabled={busy} onClick={startTotp}>{t('Utiliser une application d’authentification')}</button>
        </div>
      )}
    </section>
  ) : (
    <section id="verification" className="card col set-card" aria-labelledby="t-2fa">
      <h2 id="t-2fa">{t('Vérification en deux étapes')}</h2>
      <p className="small" style={{ margin: 0 }}>
        <span className="status-ok strong"><Icon name="check" size={16} /> {t('Activée')}</span>
        {' · '}{tf.required ? t('Obligatoire pour votre compte.') : t('Demandée à la connexion, sauf sur vos appareils de confiance (14 jours).')}
      </p>

      <h3 className="sec-sub">{t('Clés d’accès')}</h3>
      {tf.passkeys.length > 0 && (
        <ul className="list">{tf.passkeys.map(k => {
          const lastOne = tf.required && !tf.totp_enabled && tf.passkeys.length === 1
          return (
            <li key={k.id}>
              <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
                <span className="ellipsis">{k.name || t('Clé d’accès')}</span>
                <span className="tiny muted">{k.last_used_at ? t('Utilisée {ago}', { ago: fmtAgo(k.last_used_at) }) : k.created_at ? t('Ajoutée {ago}', { ago: fmtAgo(k.created_at) }) : t('Jamais utilisée')}</span>
              </span>
              {!lastOne && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => dropKey(k)}>{t('Retirer')}</button>}
            </li>
          )
        })}</ul>
      )}
      {keysOk ? (
        <button type="button" className="btn btn-sm sec-start" disabled={busy} onClick={newKey}><Icon name="plus" size={16} />{tf.passkeys.length ? t('Ajouter une autre clé d’accès') : t('Ajouter une clé d’accès')}</button>
      ) : tf.passkeys.length === 0 && <p className="tiny muted" style={{ margin: 0 }}>{t('Ce navigateur ne sait pas créer de clé d’accès.')}</p>}

      <h3 className="sec-sub">{t('Application d’authentification')}</h3>
      {setup ? totpSetupForm : tf.totp_enabled ? (
        <div className="row" style={{ gap: 8, justifyContent: 'space-between', flexWrap: 'nowrap' }}>
          <span className="small">{t('Activée : un code à 6 chiffres, sans réseau.')}</span>
          {!(tf.required && tf.passkeys.length === 0) && <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => setAsk('disable')}>{t('Désactiver')}</button>}
        </div>
      ) : (
        <div className="row" style={{ gap: 8, justifyContent: 'space-between', flexWrap: 'nowrap' }}>
          <span className="small muted">{t('Un code à 6 chiffres sur votre téléphone, en secours de la clé d’accès.')}</span>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={startTotp}>{t('Configurer')}</button>
        </div>
      )}

      <h3 className="sec-sub">{t('Codes de secours')}</h3>
      <div className="row" style={{ gap: 8, justifyContent: 'space-between', flexWrap: 'nowrap' }}>
        <span className={`small${tf.recovery_remaining <= 2 ? ' status-warn' : ''}`}>
          {tf.recovery_remaining === 0 ? t('Plus aucun code : créez-en de nouveaux.')
            : tf.recovery_remaining === 1 ? t('1 code restant, à usage unique.') : t('{n} codes restants, à usage unique.', { n: tf.recovery_remaining })}
        </span>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={regen}>{t('Nouveaux codes')}</button>
      </div>
    </section>
  )

  return (
    <>
      <SetHead title={t('Sécurité et connexion')} />
      {note && <div ref={noteRef}><Msg kind={note.kind}>{note.text}</Msg></div>}
      {loadErr && !tf && !devs && <Msg kind="err">{loadErr}</Msg>}
      {!enabled && verification}

      <section id="appareils" className="card col set-card" aria-labelledby="t-dev">
        <h2 id="t-dev">{devs ? t('Appareils connectés · {n}', { n: sessions.length }) : t('Appareils connectés')}</h2>
        {!devs ? <Skeleton h={56} n={2} /> : (
          <>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Un appareil que vous ne connaissez pas ? Déconnectez-le, puis changez votre mot de passe.')}</p>
            <ul className="list">{shown.map(s => {
              const where = appLabel(s.app, s.kind)
              return (
                <li key={`${s.kind}${s.id}`}>
                  <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
                    <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                      <span className="strong ellipsis">{s.label}</span>
                      {s.current && <span className="chip chip-sm">{t('Cet appareil')}</span>}
                      {s.trusted && <span className="chip chip-sm">{t('Appareil de confiance')}</span>}
                    </span>
                    <span className="tiny muted">{[where && t(where), s.last_seen_at && !s.current ? t('dernière activité {ago}', { ago: fmtAgo(s.last_seen_at) }) : ''].filter(Boolean).join(' · ')}</span>
                  </span>
                  <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => revoke(s)}>{t('Déconnecter')}</button>
                </li>
              )
            })}</ul>
            {shown.length < sessions.length && (
              <button type="button" className="btn btn-sm btn-ghost sec-start" onClick={() => setAll(true)}>{t('Afficher les {n} autres', { n: sessions.length - shown.length })}</button>
            )}
            {others > 0 && <button type="button" className="btn sec-start" disabled={busy} onClick={revokeOthers}><Icon name="logout" size={16} />{t('Déconnecter tous les autres appareils')}</button>}
          </>
        )}
      </section>

      {enabled && verification}

      {trusted.length > 0 && (
        <section id="confiance" className="card col set-card" aria-labelledby="t-trust">
          <h2 id="t-trust">{t('Appareils de confiance')}</h2>
          <p className="tiny muted" style={{ margin: 0 }}>{t('« C’est mon appareil » coché à la connexion : sur ces navigateurs, la vérification en deux étapes n’est redemandée que toutes les 2 semaines.')}</p>
          <ul className="list">{trusted.map(d => (
            <li key={d.id}>
              <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
                <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  <span className="strong ellipsis">{d.label}</span>
                  {d.current && <span className="chip chip-sm">{t('Cet appareil')}</span>}
                </span>
                <span className="tiny muted">{t('Jusqu’au {date}', { date: until(d.expires_at) })}</span>
              </span>
              <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => dropTrust(d)}>{t('Retirer')}</button>
            </li>
          ))}</ul>
        </section>
      )}

      <section id="mot-de-passe" className="card col set-card" aria-labelledby="t-pw">
        <h2 id="t-pw">{t('Mot de passe')}</h2>
        {pwSection === 'apple' ? (
          <p className="small muted" style={{ margin: 0 }}>{t('Compte créé avec Apple : la connexion passe par Apple, sans mot de passe.')}</p>
        ) : (
          <div className="row" style={{ gap: 8, justifyContent: 'space-between', flexWrap: 'nowrap' }}>
            <span className="small muted">{google ? t('Compte créé avec Google : pas de mot de passe. Vous pouvez en créer un.') : t('Le changer déconnecte vos autres appareils.')}</span>
            <Link className="btn btn-sm" to="/reglages/compte#mot-de-passe">{google ? t('Créer un mot de passe') : t('Changer')}</Link>
          </div>
        )}
      </section>

      {codes && <Codes codes={codes} onClose={() => setCodes(null)} />}
      {ask === 'disable' && (
        <CodeSheet title={t('Désactiver l’application d’authentification')} danger action={t('Désactiver')} onClose={() => setAsk(null)} onSubmit={disableTotp}
          intro={tf && tf.passkeys.length ? t('Vos clés d’accès restent actives.') : t('La vérification en deux étapes sera désactivée : votre mot de passe suffira pour entrer.')} />
      )}
      {ask === 'regen' && (
        <CodeSheet title={t('Nouveaux codes de secours')} action={t('Créer de nouveaux codes')} onClose={() => setAsk(null)} onSubmit={regenWithCode}
          intro={t('Les anciens codes ne marcheront plus.')} />
      )}
      {dialog}
    </>
  )
}
