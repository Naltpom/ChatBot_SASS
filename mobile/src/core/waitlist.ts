// FICHIER COPIÉ depuis shared/cm-core/waitlist.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Liste d'attente de la bêta : prénom proposé et affiché sur le ticket, choix du questionnaire, pseudos des réseaux.
// Communs au site (cm/src/pages/Waitlist.tsx, questionnaire écran par écran) et à l'app (mobile/src/app/waitlist.tsx,
// formulaire sur une page) : les deux écrans diffèrent, les règles et les textes non.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici ; les libellés sont des clés françaises,
// traduites par l'appelant (dictionnaire commun : i18n-en-lancement.ts).
import type { BetaAccounts, BetaNetwork, BetaPrice, BetaRole } from './api-launch.ts'

// ---- Prénom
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
  const name = (me?.name || '').trim().replace(/\s+/g, ' ')
  return name && !nameFromEmail(name, me?.email) ? name : ''
}

/** Premier mot du prénom ou du nom, pour « Salut Camille ». */
export function greetName(name: string): string {
  return name.trim().split(/\s+/)[0] || ''
}

// ---- Choix du questionnaire : [valeur envoyée à l'API, libellé français], dans l'ordre affiché.
// Tableaux modifiables (pas `readonly`) : les écrans les passent tels quels à leurs fonctions de libellé.

export const BETA_ROLES: [BetaRole, string][] = [
  ['cm', 'Community manager'], ['createur', 'Créateur ou créatrice'], ['agence', 'Agence'], ['marque', 'Marque'], ['autre', 'Autre'],
]
export const BETA_ACCOUNTS: [BetaAccounts, string][] = [['1', '1'], ['2-5', '2 à 5'], ['6-20', '6 à 20'], ['20+', 'Plus de 20']]
export const BETA_PRICES: [BetaPrice, string][] = [
  ['gratuit', 'Seulement si c’est gratuit'], ['0-5', 'Moins de 5 €'], ['5-10', '5 à 10 €'], ['10-20', '10 à 20 €'],
  ['20-50', '20 à 50 €'], ['50+', 'Plus de 50 €'], ['nsp', 'Je ne sais pas encore'],
]

// ---- Pseudos des réseaux
// Réseaux du formulaire de la bêta (BetaNetwork, champs fixes du contrat de l'API), pas le registre des plateformes.

const HANDLE = /^[A-Za-z0-9._]{1,30}$/
const YOUTUBE = /^(@[A-Za-z0-9._-]{3,30}|(https?:\/\/)?(www\.|m\.)?youtube\.com\/[A-Za-z0-9@/._?=&-]{2,90})$/

/** Même règle que l'API (routers/cm_launch.py, _handle / _youtube) : vrai si le pseudo ou le lien est accepté
 *  (champ vide compris : la question est facultative). Vérifié avant l'envoi pour montrer l'erreur sous le champ,
 *  plutôt que de laisser le serveur refuser tout le formulaire. */
export function validHandle(p: BetaNetwork, value: string): boolean {
  let v = value.trim()
  if (!v) return true
  if (p === 'youtube') {
    if (!/^(@|http|www\.|youtube\.|m\.)/.test(v)) v = '@' + v
    return YOUTUBE.test(v)
  }
  v = v.replace(/^https?:\/\/(www\.)?(instagram\.com|tiktok\.com)\/@?/, '').replace(/^\/+|\/+$/g, '').replace(/^@+/, '')
  return HANDLE.test(v)
}

/** Message montré sous un pseudo refusé par validHandle (clé française). */
export const handleError = (p: BetaNetwork): string => p === 'youtube'
  ? '@chaîne ou lien de la chaîne YouTube.'
  : 'Pseudo sans espace ni accent (lettres, chiffres, point, tiret bas).'

// ---- Compte Chapote venu d'une autre app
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
