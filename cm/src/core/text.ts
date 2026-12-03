// FICHIER COPIÉ depuis shared/cm-core/text.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles de texte communes au site (cm/) et à l'app (mobile/) : recherche sans accents, e-mails.
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.

/** Forme de recherche : sans accents, en minuscules et, par défaut, sans le @ de tête (« @Élodie » trouve
 *  « elodie » : on tape souvent un pseudo avec son @). `{ at: false }` garde le @ (texte qui n'est pas un pseudo). */
export function fold(s: string, { at = true }: { at?: boolean } = {}): string {
  const f = s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  return at ? f.replace(/^@/, '') : f
}

// Deux règles d'e-mail, chacune à sa place :
// - la large (x@y.z) pour une adresse qu'un membre saisit pour quelqu'un d'autre (invitation, partage, comptes) :
//   l'API la vérifie et l'e-mail d'invitation dira vite si elle est fausse ;
// - la stricte (domaine d'au moins 2 lettres) pour sa propre adresse (inscription, contact, connexion, liste
//   d'attente) : « toi@gmail.c » est presque toujours une faute de frappe, signalée avant l'envoi.
/** Adresse e-mail plausible (règle large : x@y.z), espaces autour ignorés. */
export const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim())
/** Adresse e-mail complète (règle stricte : domaine de 2 lettres au moins), espaces autour ignorés. */
export const isEmailStrict = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim())
