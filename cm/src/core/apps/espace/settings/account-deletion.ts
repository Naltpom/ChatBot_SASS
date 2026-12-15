// FICHIER COPIÉ depuis shared/cm-core/apps/espace/settings/account-deletion.ts : ne le modifiez pas ici (node shared/sync.mjs).
// « Supprimer mon compte », règles et textes communs au site (cm/) et à l'app (mobile/) : DELETE /api/auth/me ferme
// le compte tout de suite et le serveur purge les données sous DELETION_DAYS jours. Revérification : le mot de passe
// d'un compte à mot de passe, une connexion de moins de REAUTH_MINUTES minutes pour un compte Google ou Apple.
// L'e-mail à PRIVACY_EMAIL n'est qu'un repli quand le serveur ne répond pas ou ne connaît pas la route.

import type { Translate } from '../../../socle/planning-actions.ts'
import { passwordSection } from '../../../socle/sso.ts'

export const DELETION_DAYS = 7

export const REAUTH_MINUTES = 15

export const PRIVACY_EMAIL = 'rgpd@chapote.fr'

export const deletionNeedsPassword = (authSource: string | null | undefined): boolean =>
  passwordSection(authSource) === 'form'

/** `methode` de l'événement `compte_supprime` (docs/ANALYTICS.md). */
export type DeletionMethod = 'email' | 'google' | 'apple'

export function deletionMethod(authSource: string | null | undefined): DeletionMethod {
  const section = passwordSection(authSource)
  return section === 'form' ? 'email' : section
}

export const deletionWarning = (t: Translate): string =>
  t('Votre compte sera fermé tout de suite et toutes vos données Chapote supprimées sous {jours} jours (comptes connectés, planning, bibliothèque, commentaires). C’est le même compte que sur chapote.fr et music : il y sera fermé aussi. C’est définitif.', { jours: DELETION_DAYS })

/** Compte Google ou Apple : le serveur refuse une session trop ancienne, dit d'avance pour éviter un refus surprise.
 *  null pour un compte à mot de passe. */
export function deletionReauthHint(authSource: string | null | undefined, t: Translate): string | null {
  if (deletionNeedsPassword(authSource)) return null
  return t('Si votre dernière connexion date de plus de {minutes} minutes, déconnectez-vous puis reconnectez-vous d’abord.', { minutes: REAUTH_MINUTES })
}

export const deletionDone = (t: Translate): string =>
  t('Votre compte est fermé. Vos données seront supprimées sous {jours} jours.', { jours: DELETION_DAYS })

/** Repli par e-mail : réseau (0), route inconnue du serveur (404, 405) ou panne (5xx). Un refus (401, 403, 409) ou
 *  trop de tentatives (429) s'affichent tels quels : un e-mail ne les contournerait pas. */
export const deletionFallsBackToEmail = (status: number): boolean =>
  status === 0 || status === 404 || status === 405 || (status >= 500 && status <= 599)

/** E-mail de demande, en français quelle que soit la langue de l'interface : il part vers l'équipe. Il doit partir de
 *  l'adresse du compte, seule preuve que la demande vient de son titulaire. */
export function deletionRequest(email: string | null | undefined): { to: string; subject: string; body: string; href: string } {
  const subject = 'Suppression de mon compte Chapote'
  const body = `Bonjour,\n\nJe demande la suppression de mon compte Chapote et de toutes mes données.\nCompte : ${email ?? ''}\n\nMerci.`
  const href = `mailto:${PRIVACY_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
  return { to: PRIVACY_EMAIL, subject, body, href }
}

/** Texte affiché avec le lien mailto, utile aussi quand aucune messagerie ne s'ouvre. */
export function deletionFallback(email: string | null | undefined, t: Translate): { text: string; href: string } {
  return {
    text: t('Écrivez à {destinataire} depuis {email}.', { destinataire: PRIVACY_EMAIL, email: email ?? '' }),
    href: deletionRequest(email).href,
  }
}

/** Suite d'un échec de DELETE /api/auth/me : `stepup` = second facteur à valider puis nouvel essai (site seulement),
 *  `mailto` = repli par e-mail, `message` = message du serveur. */
export type DeletionOutcome = 'stepup' | 'mailto' | 'message'

export function deletionOutcome(status: number, code: string | null | undefined): DeletionOutcome {
  if (code === 'twofa_session_required') return 'stepup'
  if (deletionFallsBackToEmail(status)) return 'mailto'
  return 'message'
}

/** Réponse de DELETE /api/auth/me. */
export interface AccountDeleted { deleted: true; purge_within_days: number }

/** Code d'une erreur de DELETE /api/auth/me levée par le client HTTP du site ou de l'app (ApiError) : `data.code` d'un
 *  refus de la suppression (`detail = {code, message}`), ou `twofa_session_required`, que le serveur envoie en `detail`
 *  chaîne (`message`) ; null sinon. */
export function deletionErrorCode(e: unknown): string | null {
  const x = (typeof e === 'object' && e !== null ? e : {}) as { message?: unknown; data?: { code?: unknown } | null }
  if (typeof x.data?.code === 'string') return x.data.code
  return x.message === 'twofa_session_required' ? x.message : null
}

/** Suite d'une erreur levée par `deleteAccount`. Les deux clients HTTP lèvent une ApiError de statut 0 quand le réseau
 *  manque : une erreur sans statut vient d'ailleurs (re-vérification du second facteur) et s'affiche telle quelle. */
export function deletionErrorOutcome(e: unknown): DeletionOutcome {
  const status = (e as { status?: unknown } | null)?.status
  if (typeof status !== 'number') return 'message'
  return deletionOutcome(status, deletionErrorCode(e))
}
