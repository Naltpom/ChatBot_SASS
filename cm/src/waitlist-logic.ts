// Liste d'attente : prénom proposé et affiché sur le ticket. Même règle dans l'app (mobile/src/lib/waitlist-logic.ts).
// L'inscription par e-mail pose le début de l'adresse comme nom du compte (« attente-m ») : ce n'est pas un prénom,
// on ne le propose ni ne l'affiche. Un vrai prénom : celui de l'étape « Vos informations », sinon le nom du compte
// (Google, ou saisi ici) quand il ne vient pas de l'adresse.

/** Nom du compte tiré de l'adresse e-mail (début de l'adresse, en minuscules, ou l'adresse entière). */
export function nameFromEmail(name: string, email?: string | null): boolean {
  const n = name.trim().toLowerCase()
  const mail = (email || '').trim().toLowerCase()
  if (n.includes('@') || n === 'nouveau compte') return true
  const local = mail.split('@')[0]
  // Le nom est pris dans l'adresse telle que tapée (majuscules gardées : « Attente-m », « Nathan.Provost »).
  if (!local || (n !== local && n !== local.slice(0, 60))) return false
  // Même texte que le début de l'adresse : un seul mot de lettres avec majuscule (« Nathan ») se lit comme un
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

// Un compte Chapote, une adhésion par app : quelqu'un qui n'a qu'un compte chapote.fr ou music arrive connecté sur cm,
// sur la liste d'attente (adhésion « waitlist »), comme une nouvelle personne. L'accueil lui dit pourquoi.
const APP_LABEL: Record<string, string> = { chapote: 'chapote.fr', music: 'music.chapote.fr', emails: 'emails.chapote.fr' }

/** Autres apps Chapote où la personne a déjà accès (adhésion active, hors cm), en clair ; [] sinon. */
export function otherChapoteApps(me: { memberships?: { app: string; status: string }[] } | null | undefined): string[] {
  const out: string[] = []
  for (const m of me?.memberships || []) {
    if (m.status !== 'active' || m.app === 'cm' || m.app.startsWith('cm-')) continue
    const label = APP_LABEL[m.app] || m.app
    if (!out.includes(label)) out.push(label)
  }
  return out
}

