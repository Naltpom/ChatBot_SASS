// Questionnaire de la liste d'attente (pages/Waitlist.tsx) : la logique sans React, testée (waitlist-wizard.test.ts).
// Un écran par question ; `step` côté API = dernière étape franchie (api/src/models/cm_launch.py, STEP_DONE = 7).
import type { BetaAccounts } from '../api'

export type Screen = 'intro' | 'role' | 'accounts' | 'networks' | 'price' | 'tests' | 'message'
/** Ordre du questionnaire. Finir l'écran i = étape i + 1 franchie ; finir « message » = demande finalisée (7). */
export const FLOW: Screen[] = ['intro', 'role', 'accounts', 'networks', 'price', 'tests', 'message']
export const STEP_DONE = 7
/** Nombre de questions annoncé dans l'intro (tout sauf l'intro). */
export const QUESTIONS = FLOW.length - 1

/** Écran où reprendre : celui qui suit la dernière étape franchie. */
export function resumeScreen(step: number | null | undefined): Screen {
  const i = Math.max(0, Math.min(FLOW.length - 1, Math.floor(step || 0)))
  return FLOW[i]
}

/** Progression affichée : la barre part de 40 % (le compte est déjà créé) et monte de 10 par question. */
export function progress(screen: Screen | 'ticket'): number {
  if (screen === 'ticket') return 100
  const i = FLOW.indexOf(screen)
  return i <= 0 ? 0 : 40 + (i - 1) * 10
}

/** Nombre de comptes à indiquer pour que le compteur passe au vert : le bas de la tranche, 5 au plus. */
export function networkTarget(accounts: BetaAccounts | null | undefined): number {
  switch (accounts) {
    case '2-5': return 2
    case '6-20': case '20+': return 5
    default: return 1
  }
}

export type CountTone = 'none' | 'low' | 'ok'
/** Couleur du compteur : gris à zéro (la question est facultative), orange en dessous de l'objectif, vert atteint. */
export function countTone(n: number, target: number): CountTone {
  return n <= 0 ? 'none' : n < target ? 'low' : 'ok'
}

// Pseudos des réseaux (validHandle, handleError) et prénom de l'accueil (greetName) : règles communes avec l'app
// (core/waitlist.ts).
