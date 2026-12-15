// Étapes « Comment ça marche » de l'accueil : le vrai parcours d'une personne qui s'inscrit. En bêta privée, la liste
// d'attente passe avant les étapes de /bienvenue ; app ouverte, l'inscription mène droit à /bienvenue.
// Textes : clés françaises à passer à t().
import { WELCOME_STEPS } from '../../../lib/onboarding.ts'

export interface Step { title: string; text: string }

type WelcomeStep = (typeof WELCOME_STEPS)[number]

/** Bêta privée : ce que vit une personne avant d'avoir l'accès (Waitlist.tsx). */
export const BETA_STEPS: readonly Step[] = [
  { title: 'Inscris-toi', text: 'Avec ton e-mail, Google ou Apple : ta place sur la liste d’attente est réservée dès ton arrivée.' },
  { title: 'Reçois ton ticket', text: 'Réponds à quelques questions sur ta façon de publier : ton ticket et ton numéro arrivent par e-mail.' },
  { title: 'Ouverture', text: 'Les places s’ouvrent par petits groupes. Un e-mail te prévient quand c’est ton tour.' },
]

/** Texte de l'accueil sous chaque étape de /bienvenue ; le titre est celui de l'écran. */
const WELCOME_TEXT: Record<WelcomeStep, string> = {
  'Tes informations': 'Ton prénom, ton nom et ta date de naissance.',
  'Tes comptes': 'Relie tes réseaux par leur page de connexion officielle.',
  'Première vidéo': 'Choisis la vidéo, les comptes et l’heure. Chapote CM publie, même ordinateur éteint.',
}

export function landingSteps(beta: boolean): Step[] {
  const welcome = WELCOME_STEPS.map(title => ({ title, text: WELCOME_TEXT[title] }))
  return beta ? [...BETA_STEPS, ...welcome] : welcome
}
