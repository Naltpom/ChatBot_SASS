// « Supprimer mon compte » du site, sans React (testé : delete-account-logic.test.ts) : ce que l'écran affiche après
// un échec de la suppression.
import type { Translate } from '../../../core/socle/planning-actions.ts'
import { deletionErrorOutcome, deletionFallback } from '../../../core/apps/espace/settings/account-deletion.ts'

export type DeletionFailure =
  | { kind: 'mailto'; text: string; href: string }
  | { kind: 'message'; text: string }

/** Erreur restée après la re-vérification : un second facteur encore demandé se dit en clair, car le serveur ne
 *  renvoie alors qu'un code ; une session perdue aussi, car le message du serveur ne dit pas quoi faire. */
export function deletionFailure(e: unknown, email: string | null | undefined, t: Translate): DeletionFailure {
  const outcome = deletionErrorOutcome(e)
  if (outcome === 'mailto') return { kind: 'mailto', ...deletionFallback(email, t) }
  if (outcome === 'stepup') return { kind: 'message', text: t('Cette action demande votre second facteur, même sur un appareil de confiance.') }
  if ((e as { status?: unknown } | null)?.status === 401) return { kind: 'message', text: t('Votre session a expiré : reconnectez-vous puis recommencez.') }
  const message = (e as { message?: unknown } | null)?.message
  return { kind: 'message', text: typeof message === 'string' ? message : String(e) }
}

/** Un envoi de la suppression. Le serveur ferme les sessions avant de répondre (il attend encore Apple) : les 401 des
 *  appels de fond reçus pendant l'envoi ne sont pas une « session expirée ». Échec : la session reste, eux le redeviennent. */
export async function sendWhileLeaving<T>(expectSignOut: (on?: boolean) => void, send: () => Promise<T>): Promise<T> {
  expectSignOut(true)
  try { return await send() } catch (e) { expectSignOut(false); throw e }
}
