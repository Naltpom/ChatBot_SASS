// Re-vérification de l'administration dans l'app. Le téléphone a une session sans la marque « second facteur » :
// l'API d'administration répond 403 `twofa_session_required`. On demande alors le code de l'application
// d'authentification, un code de secours ou l'empreinte de ce téléphone (comme à la connexion), le serveur rend une
// session vérifiée d'une heure (POST /api/cm/mobile/step-up), et l'appel est relancé.
//
//   await adminCall(() => getAdminDashboard())     // relancé une fois après la vérification
//
// Une seule fenêtre à la fois, même si plusieurs appels la demandent. `<StepUpHost />` : une fois, sous le thème.
import { useEffect, useRef, useState } from 'react'
import { Platform, View } from 'react-native'
import { stepUpChallenge, stepUpVerify, type StepUpChallenge } from '../../../lib/admin-public-api'
import { setVerifiedSession } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { needsSetup, needsStepUp, recoveryFirst } from '../../../lib/security-logic'
import { useChanged } from '../../../lib/hooks'
import { Button, Field, Msg, Sheet, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'

export class StepUpCancelled extends Error {
  constructor() { super(t('Vérification annulée.')) }
}

type Pending = { challenge: StepUpChallenge; resolve: () => void; reject: (e: Error) => void }
let show: ((p: Pending) => void) | null = null
let inFlight: Promise<void> | null = null

/** Demande le second facteur ; résolue quand la session du téléphone est vérifiée. */
function verify(): Promise<void> {
  if (inFlight) return inFlight
  inFlight = (async () => {
    let challenge: StepUpChallenge
    try { challenge = await stepUpChallenge() }
    catch (e) {
      if (needsSetup(e)) throw new Error(t('L’administration demande la vérification en deux étapes : activez-la dans Réglages → Sécurité et connexion.'), { cause: e })
      throw e
    }
    await new Promise<void>((resolve, reject) => {
      if (!show) { reject(new StepUpCancelled()); return }
      show({ challenge, resolve, reject })
    })
  })().finally(() => { inFlight = null })
  return inFlight
}

/** Appel de l'API d'administration, avec re-vérification si l'API la demande. */
export async function adminCall<T>(fn: () => Promise<T>): Promise<T> {
  try { return await fn() }
  catch (e) {
    if (!needsStepUp(e)) throw e
    await verify()
    return fn()
  }
}

/** Message d'une erreur de l'administration, en clair ; vide si la personne a fermé la fenêtre. */
export function adminError(e: unknown): string {
  if (e instanceof StepUpCancelled) return ''
  if (needsSetup(e)) return t('L’administration demande la vérification en deux étapes : activez-la dans Réglages → Sécurité et connexion.')
  return (e as Error)?.message || t('Erreur')
}

export function StepUpHost() {
  const [p, setP] = useState<Pending | null>(null)
  const [code, setCode] = useState('')
  const [recovery, setRecovery] = useState(false)
  const [err, setErr] = useState('')
  const [bio, setBio] = useState(false)
  const done = useRef(false)

  useEffect(() => {
    show = next => { done.current = false; setCode(''); setErr(''); setRecovery(recoveryFirst(next.challenge.methods)); setP(next) }
    return () => { show = null }
  }, [])

  // Empreinte de ce téléphone pour ce compte (pas sur la version web).
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- sans effet sur le chargement : app/_layout importe déjà lib/passkey au démarrage ; un import statique ferait de même
  const { challengeUser, passkeyAvailable, passkeyDone } = require('../../../lib/passkey') as typeof import('../../../lib/passkey')
  const bioUser = p && Platform.OS !== 'web' && passkeyAvailable ? challengeUser(p.challenge.challenge) : null
  const challengeChanged = useChanged(p?.challenge.challenge)
  if (challengeChanged && !bioUser) setBio(false)
  useEffect(() => {
    if (bioUser) passkeyDone(bioUser).then(setBio).catch(() => setBio(false))
  }, [p?.challenge.challenge]) // eslint-disable-line react-hooks/exhaustive-deps -- p suivi par son défi : l'empreinte de ce téléphone se cherche une fois par demande

  const finish = (s: { session: string; expires_in: number }) => {
    setVerifiedSession(s.session, s.expires_in)
    done.current = true
    p?.resolve()
    setP(null)
  }
  const close = () => { if (!done.current) p?.reject(new StepUpCancelled()); setP(null) }

  const viaCode = async (value = code) => {
    if (!p) return
    setErr('')
    try { finish(await stepUpVerify({ challenge: p.challenge.challenge, method: recovery ? 'recovery' : 'totp', code: value.trim() })) }
    catch (e) { setErr((e as Error)?.message || t('Code refusé')) }
  }
  const viaBio = async () => {
    if (!p) return
    setErr('')
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- même cas que plus haut : lib/passkey est déjà chargé au démarrage par app/_layout
    const { challengeUser, readPasskey, passkeyError } = require('../../../lib/passkey') as typeof import('../../../lib/passkey')
    try {
      const uid = challengeUser(p.challenge.challenge)
      if (!uid) throw new Error('NoKey')
      const key = await readPasskey(uid)
      finish(await stepUpVerify({ challenge: p.challenge.challenge, method: 'biometric', key_id: key.id, secret: key.secret }))
    } catch (e) { setErr(passkeyError(e)) }
  }

  const m = p?.challenge.methods
  return (
    <Sheet visible={!!p} title={t('Confirmez que c’est vous')} onClose={close}>
      <Txt small muted>{t('L’administration demande votre second facteur, même sur ce téléphone. Valable une heure.')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {bio ? <Button kind="primary" icon="shield" title={t('Confirmer avec l’empreinte')} onPress={viaBio} /> : null}
      {m && (m.totp || m.recovery) ? (
        <>
          <Field label={recovery ? t('Code de secours') : t('Code à 6 chiffres')} value={code} autoFocus={!bio}
            onChangeText={v => { setCode(v); if (!recovery && /^\d{6}$/.test(v)) viaCode(v) }}
            keyboardType={recovery ? 'default' : 'number-pad'} textContentType="oneTimeCode" autoComplete="one-time-code"
            autoCapitalize="none" autoCorrect={false} onSubmitEditing={() => viaCode()} />
          <Button kind={bio ? 'secondary' : 'primary'} title={t('Valider')} onPress={() => viaCode()} disabled={code.trim().length < 6} />
          {m.totp && m.recovery ? <Button kind="ghost" title={recovery ? t('Utiliser le code de l’application') : t('Utiliser un code de secours')}
            onPress={() => { setRecovery(!recovery); setCode('') }} /> : null}
        </>
      ) : !bio ? <Msg>{t('Ce compte n’a qu’une clé d’accès : confirmez depuis le site, ou activez l’empreinte de ce téléphone dans Réglages → Sécurité et connexion.')}</Msg> : null}
      <View style={{ height: space.sm }} />
    </Sheet>
  )
}
