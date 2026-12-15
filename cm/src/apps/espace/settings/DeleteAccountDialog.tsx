// « Supprimer mon compte » : avertissement, mot de passe (compte à mot de passe) ou rappel de reconnexion (Google,
// Apple), puis DELETE /api/auth/me. Session ouverte par un appareil de confiance : re-vérification (StepUp) puis
// nouvel essai. Après la suppression, la session du navigateur est terminée comme une déconnexion : le serveur l'a
// déjà fermée et l'échec de /logout est attendu. Les 401 des appels de fond reçus de l'envoi du DELETE à OK ne sont
// pas une « session expirée » (sendWhileLeaving) ; pas pendant la re-vérification, où rien n'est encore fermé.
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { deleteAccount } from '../../../api'
import { track } from '../../../lib/analytics'
import { deletionDone, deletionMethod, deletionNeedsPassword, deletionReauthHint, deletionWarning } from '../../../core/apps/espace/settings/account-deletion.ts'
import { stepUpCancelled, useStepUp } from './StepUp'
import { Msg, Sheet } from '../../../ui/ui'
import { PasswordInput } from '../../../ui/fields'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { deletionFailure, sendWhileLeaving, type DeletionFailure } from './delete-account-logic'

export default function DeleteAccountDialog({ onClose }: { onClose: () => void }) {
  const { me, signOut, expectSignOut } = useSession()
  const navigate = useNavigate()
  const { guard, dialog } = useStepUp()
  const cancel = useRef<HTMLButtonElement>(null)
  const ok = useRef<HTMLButtonElement>(null)
  const finishing = useRef(false)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<DeletionFailure | null>(null)
  const [done, setDone] = useState(false)
  const needsPassword = deletionNeedsPassword(me?.auth_source)
  const hint = deletionReauthHint(me?.auth_source, t)

  const confirm = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || (needsPassword && !password)) return
    setBusy(true); setFailure(null)
    try {
      await guard(() => sendWhileLeaving(expectSignOut, () => deleteAccount(needsPassword ? password : undefined)))
      track('compte_supprime', { methode: deletionMethod(me?.auth_source) })
      setDone(true)
    } catch (err) {
      if (!stepUpCancelled(err)) setFailure(deletionFailure(err, me?.email, t))
    } finally {
      setBusy(false)
    }
  }

  const finish = async () => {
    if (finishing.current) return
    finishing.current = true
    await signOut().catch(() => {})
    navigate('/connexion', { replace: true })
  }

  // Clé propre : sans elle, React garde la fenêtre de confirmation et le focus n'est pas posé sur OK.
  if (done) {
    return (
      <Sheet key="done" role="alertdialog" className="confirm-sheet" title={t('Compte fermé')} labelledBy="delete-done-title"
             describedBy="delete-done-msg" initialFocus={ok} onClose={finish}>
        <p id="delete-done-msg" className="confirm-msg">{deletionDone(t)}</p>
        <div className="confirm-actions">
          <button type="button" className="btn btn-primary" ref={ok} onClick={finish}>{t('OK')}</button>
        </div>
      </Sheet>
    )
  }

  return (
    <>
      <Sheet role="alertdialog" className="confirm-sheet" title={t('Supprimer mon compte')} labelledBy="delete-title"
             describedBy="delete-warning" initialFocus={cancel} locked={busy} onClose={() => { if (!busy) onClose() }}>
        <form className="col" style={{ gap: 14 }} onSubmit={confirm}>
          <p id="delete-warning" className="confirm-msg">{deletionWarning(t)}</p>
          {needsPassword ? (
            <div className="field">
              <label htmlFor="delete-password">{t('Mot de passe')}</label>
              <PasswordInput id="delete-password" value={password} onChange={setPassword} autoComplete="current-password" />
            </div>
          ) : hint && <p className="small muted" style={{ margin: 0 }}>{hint}</p>}
          {failure?.kind === 'message' && <Msg kind="err">{failure.text}</Msg>}
          {failure?.kind === 'mailto' && (
            <Msg kind="err">
              {t('La suppression n’a pas abouti.')} {failure.text}{' '}
              <a href={failure.href}>{t('Écrire l’e-mail')}</a>
            </Msg>
          )}
          <div className="confirm-actions">
            <button type="button" className="btn" ref={cancel} disabled={busy} onClick={onClose}>{t('Annuler')}</button>
            {/* aria-disabled pendant l'envoi : désactivé, le bouton perdrait le focus, qui sortirait de la fenêtre. */}
            <button type="submit" className="btn btn-danger-fill" aria-disabled={busy} disabled={!busy && needsPassword && !password}>
              {busy ? t('Suppression…') : t('Confirmer')}
            </button>
          </div>
        </form>
      </Sheet>
      {dialog}
    </>
  )
}
