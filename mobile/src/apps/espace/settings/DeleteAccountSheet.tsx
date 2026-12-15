// Fenêtre « Supprimer mon compte » de Mon compte : avertissement, mot de passe ou rappel de reconnexion, puis
// DELETE /api/auth/me. Quand il répond, le serveur a déjà fermé ce téléphone : la fin de session est locale, sans
// appel de déconnexion qui ne recevrait qu'un refus.
import { useEffect, useRef, useState } from 'react'
import { AccessibilityInfo, Linking } from 'react-native'
import { deleteAccount, type Me } from '../../../lib/api'
import { forgetDevice } from '../../../lib/http'
import { track } from '../../../lib/analytics'
import { t } from '../../../lib/i18n'
import { Button, Field, Msg, Sheet, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { deletionDone, deletionMethod, deletionNeedsPassword, deletionReauthHint, deletionWarning } from '../../../core/apps/espace/settings/account-deletion.ts'
import { deletionErrorView, type DeletionErrorView } from './account-delete-logic'

export function DeleteAccountSheet({ visible, me, onClose }: { visible: boolean; me: Me | null; onClose: () => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<DeletionErrorView | null>(null)
  const [busy, setBusy] = useState(false)
  const needsPassword = deletionNeedsPassword(me?.auth_source)
  const hint = deletionReauthHint(me?.auth_source, t)
  const ready = !needsPassword || password.length > 0

  // Un échec arrivé après la fermeture de la fenêtre n'y serait affiché qu'à la réouverture : il est ignoré.
  const shown = useRef(visible)
  useEffect(() => { shown.current = visible }, [visible])

  const close = () => { setPassword(''); setError(null); onClose() }
  const confirm = async () => {
    if (!ready || busy) return
    setBusy(true)
    setError(null)
    try {
      await deleteAccount(needsPassword ? password : undefined)
    } catch (e) {
      if (!shown.current) return
      const view = deletionErrorView(e, me?.email, t)
      setError(view)
      if (view.kind === 'mailto') AccessibilityInfo.announceForAccessibility(view.text)
      return
    } finally {
      setBusy(false)
    }
    track('compte_supprime', { methode: deletionMethod(me?.auth_source) })
    void forgetDevice()
    close()
    // Après la fermeture de la fenêtre : iOS n'en ouvre pas une autre pendant qu'elle se ferme.
    setTimeout(() => showDialog(t('Compte fermé'), deletionDone(t)), 300)
  }

  return (
    <Sheet visible={visible} title={t('Supprimer mon compte')} onClose={close}>
      <Txt>{deletionWarning(t)}</Txt>
      {needsPassword ? (
        <Field label={t('Mot de passe')} value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password"
          textContentType="password" autoCapitalize="none" autoCorrect={false} onSubmitEditing={confirm} />
      ) : hint ? <Txt small muted>{hint}</Txt> : null}
      {error?.kind === 'mailto' ? (
        <Msg kind="warn">
          <Txt small selectable>{error.text}</Txt>
          <Button title={t('Envoyer la demande par e-mail')} icon="external" style={{ marginTop: 8 }}
            onPress={() => { Linking.openURL(error.href).catch(() => {}) }} />
        </Msg>
      ) : error ? <Msg kind="err">{error.text}</Msg> : null}
      <Button kind="destructive" icon="trash" title={t('Confirmer la suppression')} onPress={confirm} disabled={!ready} loading={busy} />
      <Button kind="ghost" title={t('Annuler')} onPress={close} />
    </Sheet>
  )
}
