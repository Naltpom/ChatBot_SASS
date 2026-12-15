// Choix de la fenêtre « Supprimer mon compte » de l'app, testés sans téléphone.
import { deletionErrorOutcome, deletionFallback } from '../../../core/apps/espace/settings/account-deletion.ts'
import type { Translate } from '../../../core/socle/planning-actions.ts'
import { errorInfo } from '../../../lib/session-logic.ts'

export type DeletionErrorView = { kind: 'message'; text: string } | { kind: 'mailto'; text: string; href: string }

/** Échec de DELETE /api/auth/me. Le second facteur (`stepup`) se valide sur le site seulement : l'app y renvoie avec
 *  une phrase, jamais le code brut du serveur. */
export function deletionErrorView(e: unknown, email: string | null | undefined, t: Translate): DeletionErrorView {
  const outcome = deletionErrorOutcome(e)
  if (outcome === 'mailto') return { kind: 'mailto', ...deletionFallback(email, t) }
  if (outcome === 'stepup') return { kind: 'message', text: t('Vérification en deux étapes demandée : supprimez votre compte depuis le site cm.chapote.fr, Réglages → Mon compte.') }
  return { kind: 'message', text: errorInfo(e).message || t('Erreur') }
}
