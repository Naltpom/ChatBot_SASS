// Règle de Mon compte sans React (testée dans account-logic.test.ts) : ce que montre la section « Mot de passe »
// selon le fournisseur du compte (`auth_source` de GET /api/auth/me).

/** `form` : changer ou réinitialiser le mot de passe ; `google`, `apple` : compte sans mot de passe, dont l'API refuse
 *  le changement et n'envoie pas de lien de réinitialisation. Une valeur inconnue garde le formulaire. */
export type PasswordSection = 'form' | 'google' | 'apple'

export function passwordSection(authSource: string | null | undefined): PasswordSection {
  if (authSource === 'google' || authSource === 'apple') return authSource
  return 'form'
}
