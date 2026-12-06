// Carte de la liste d'attente pour une adresse e-mail pas encore confirmée : renvoi du lien du mail et relecture de
// l'état après confirmation dans un autre onglet.
import { useState } from 'react'
import { ApiError, getLaunchMe, requestEmailVerification } from '../api'
import { Msg } from '../components/ui'
import { t } from '../i18n'
import { confirmCheckFailure } from '../waitlist-logic'

type Note = { kind: 'ok' | 'err' | 'info'; text: string } | null

export default function WaitlistEmailCard({ email, onConfirmed }: { email: string; onConfirmed: () => Promise<void> }) {
  const [busy, setBusy] = useState<'resend' | 'check' | null>(null)
  const [sent, setSent] = useState(false)
  const [note, setNote] = useState<Note>(null)

  const resend = async () => {
    setBusy('resend'); setNote(null)
    try {
      await requestEmailVerification()
      setSent(true)
      setNote({ kind: 'ok', text: t('Nouveau lien envoyé à {email}. Pense à regarder les indésirables.', { email }) })
    } catch (e) {
      setNote({ kind: 'err', text: (e as ApiError).message || t('L’envoi n’a pas marché. Réessaie dans un instant.') })
    } finally { setBusy(null) }
  }

  // Relue ici plutôt que par la session, qui garde l'état connu en cas d'erreur : il faut distinguer un échec réseau
  // d'une adresse pas encore confirmée.
  const check = async () => {
    setBusy('check'); setNote(null)
    try {
      const l = await getLaunchMe()
      if (l.email_confirmed) { await onConfirmed(); return }
      setNote({ kind: 'info', text: t('Ton adresse n’est pas encore confirmée. Ouvre le lien du mail, puis réessaie.') })
    } catch (e) {
      setNote({ kind: 'err', text: confirmCheckFailure(e) === 'offline' ? t('Le serveur ne répond pas. Réessaie dans un instant.') : (e as ApiError).message })
    } finally { setBusy(null) }
  }

  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="wz-confirm-title">
      <h2 id="wz-confirm-title" style={{ fontSize: 19, margin: 0 }}>{t('Confirme ton e-mail')}</h2>
      <p style={{ margin: 0 }}>{t('Un lien de confirmation est parti à {email}. Ouvre-le pour recevoir ton ticket et ton numéro sur la liste d’attente.', { email })}</p>
      <p className="muted small" style={{ margin: 0 }}>{t('Tu peux répondre au questionnaire en attendant.')}</p>
      {note && <Msg kind={note.kind}>{note.text}</Msg>}
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={check}>
          {busy === 'check' ? <><span className="spin" aria-hidden="true" />{t('Vérification…')}</> : t('J’ai confirmé')}
        </button>
        <button type="button" className="btn" disabled={busy !== null || sent} onClick={resend}>
          {busy === 'resend' ? <><span className="spin" aria-hidden="true" />{t('Envoi…')}</> : sent ? t('Lien envoyé') : t('Renvoyer le lien')}
        </button>
      </div>
    </section>
  )
}
