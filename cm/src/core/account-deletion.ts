// FICHIER COPIÉ depuis shared/cm-core/account-deletion.ts : ne le modifiez pas ici (node shared/sync.mjs).
// « Supprimer mon compte » (Réglages → Mon compte du site, écran Mon compte de l'app) : règles et textes communs.
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// La suppression se lance DANS le site ou l'app (règle 5.1.1(v) de l'App Store, qui refuse une suppression par
// e-mail) : DELETE /api/auth/me (api-auth.ts → deleteAccount, contrat : api/src/routers/auth.py → delete_me). Le
// serveur demande une revérification : le mot de passe d'un compte à mot de passe, une connexion de moins de
// 15 minutes pour un compte Google ou Apple. Le compte est fermé tout de suite (déconnecté partout, accès révoqué
// chez Apple) et l'équipe efface les données sous 7 jours.
// L'e-mail à l'adresse RGPD ne reste qu'en repli, quand le serveur ne sait pas encore supprimer (ancien serveur) ou
// ne répond pas. Il est écrit en français quelle que soit la langue de l'interface : il part vers l'équipe.
// La traduction est celle du projet, passée en paramètre `t` : ainsi les vérifications i18n des deux projets voient
// ces textes dans leur copie et exigent leur traduction anglaise dans le dictionnaire commun (i18n-en-*.ts).

import type { Translate } from './i18n.ts'
import { ssoSource } from './sso.ts'

/** Fonction de traduction d'un projet (type commun de i18n.ts, réexporté pour les importeurs existants). */
export type { Translate }

/** Adresse des demandes sur les données personnelles (même adresse que la politique de confidentialité). */
export const PRIVACY_EMAIL = 'rgpd@chapote.fr'

/** Délai d'effacement des données annoncé (DELETE_PURGE_DAYS du serveur). */
export const DELETION_DAYS = 7

/** Compte à mot de passe : le mot de passe est redemandé. Compte Google ou Apple : rien à saisir (connexion récente). */
export const deletionNeedsPassword = (authSource: string | null | undefined): boolean => !ssoSource(authSource)

/** Avertissement affiché avant de confirmer (titre : « Supprimer mon compte »). */
export const deletionWarning = (t: Translate) =>
  t('Votre compte sera fermé tout de suite et toutes vos données Chapote supprimées sous {jours} jours (comptes connectés, planning, bibliothèque, commentaires). C’est le même compte que sur chapote.fr et music : il y sera fermé aussi. C’est définitif.', { jours: DELETION_DAYS })

/** Compte Google ou Apple : le serveur exige une connexion récente, dit d'avance pour éviter un refus surprise. */
export function deletionSsoHint(authSource: string | null | undefined, t: Translate): string | null {
  const sso = ssoSource(authSource)
  if (!sso) return null
  return t('Compte {fournisseur} : si votre dernière connexion date de plus de 15 minutes, déconnectez-vous puis reconnectez-vous d’abord.',
    { fournisseur: sso === 'apple' ? 'Apple' : 'Google' })
}

/** Après la suppression (la session est fermée : le projet renvoie à la page de connexion). */
export const deletionDone = (t: Translate) =>
  t('Votre compte est fermé. Vos données seront supprimées sous {jours} jours.', { jours: DELETION_DAYS })

/** Refus qui justifie le repli par e-mail : réseau (0), serveur qui ne connaît pas encore la route (404, 405) ou en
 *  panne (5xx). Un refus de revérification (403) ou trop de tentatives (429) ne le justifie pas. */
export const deletionFallsBackToEmail = (status: number): boolean =>
  status === 0 || status === 404 || status === 405 || status >= 500

/** Repli : e-mail de demande, prêt à ouvrir (`href` : lien mailto encodé). En français (il part vers l'équipe) ; il doit
 *  partir de l'adresse du compte, seule preuve que la demande vient de son titulaire. */
export function deletionRequest(email: string | null | undefined): { to: string; subject: string; body: string; href: string } {
  const subject = 'Suppression de mon compte Chapote'
  const body = `Bonjour,\n\nJe demande la suppression de mon compte Chapote et de toutes mes données.\nCompte : ${email ?? ''}\n\nMerci.`
  return { to: PRIVACY_EMAIL, subject, body, href: `mailto:${PRIVACY_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}` }
}

/** Repli quand aucune application de messagerie ne s'ouvre : à qui écrire, et depuis quelle adresse. */
export const deletionFallback = (email: string | null | undefined, t: Translate) =>
  t('Écrivez à {destinataire} depuis {email}.', { destinataire: PRIVACY_EMAIL, email: email ?? '' })
