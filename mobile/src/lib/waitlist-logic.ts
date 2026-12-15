// Liste d'attente : prénom proposé et affiché sur le ticket. Même règle sur le site (cm/src/lib/waitlist-logic.ts).
// L'inscription par e-mail pose le début de l'adresse comme nom du compte (« attente-m ») : ce n'est pas un prénom,
// on ne le propose ni ne l'affiche. Un vrai prénom : celui de l'étape « Vos informations », sinon le nom du compte
// (Google, ou saisi ici) quand il ne vient pas de l'adresse.

/** Nom du compte tiré de l'adresse e-mail (début de l'adresse, en minuscules, ou l'adresse entière). */
export function nameFromEmail(name: string, email?: string | null): boolean {
  const n = name.trim().toLowerCase()
  const mail = (email || '').trim().toLowerCase()
  if (n.includes('@') || n === 'nouveau compte') return true
  const local = mail.split('@')[0]
  // Le nom est pris dans l'adresse telle que tapée (majuscules gardées : « Attente-m », « Camille.Martin »).
  if (!local || (n !== local && n !== local.slice(0, 60))) return false
  // Même texte que le début de l'adresse : un seul mot de lettres avec majuscule (« Camille ») se lit comme un
  // prénom et reste ; tout en minuscules, ou avec point, tiret, chiffre… (« attente-m »), il vient de l'adresse.
  return name.trim() === n || /[^\p{L}]/u.test(n)
}

/** Prénom à proposer dans le champ « Votre prénom » ('' : champ vide, avec un exemple). */
export function waitlistFirstName(me: { name?: string | null; email?: string | null } | null | undefined,
                                  identityFirstName?: string | null): string {
  const first = (identityFirstName || '').trim()
  if (first) return first
  const name = (me?.name || '').trim().replaceAll(/\s+/g, ' ')
  return name && !nameFromEmail(name, me?.email) ? name : ''
}

/** Carte « Confirmez votre e-mail » à la place du ticket : seulement quand l'API dit l'adresse non confirmée. Sans
 *  `email_confirmed` (API qui ne l'envoie pas), le ticket reste affiché. */
export function needsEmailConfirmation(launch: { email_confirmed?: boolean } | null | undefined): boolean {
  return launch?.email_confirmed === false
}

/** Résultat de « J’ai confirmé » : relecture en échec (null : réseau), adresse toujours non confirmée, ou confirmée. */
export function confirmCheckOutcome(launch: { email_confirmed?: boolean } | null): 'network' | 'pending' | 'confirmed' {
  if (!launch) return 'network'
  return needsEmailConfirmation(launch) ? 'pending' : 'confirmed'
}
