// Section Fonctions de /test-accueil : choix de la démo montrée par l'écran épinglé, état de chaque démo, textes
// animés. Sans React, testé (fonctions-logic.test.ts).

/** Démos, dans l'ordre du défilement. */
export const DEMOS = ['planning', 'commentaires', 'clips', 'chain'] as const
export type Demo = typeof DEMOS[number]

/** `repos` : pas encore jouée ; `joue` : la démo à l'écran ; `fin` : état final (déjà passée, ou mouvement réduit). */
export type EtatDemo = 'repos' | 'joue' | 'fin'

/** Démo à montrer d'après la part visible de chaque repère ; -1 : aucune. À égalité, la précédente garde la main si
 *  elle en est : deux repères voisins dans la bande d'observation ne font pas clignoter l'écran. Aucun repère visible
 *  (au-dessus ou au-dessous de la section) : la précédente, donc -1 tant qu'aucun repère n'a été vu, pour qu'aucune
 *  démo ne se joue avant que la section arrive. */
export function demoActive(visibles: readonly number[], precedente: number): number {
  const max = Math.max(0, ...visibles)
  if (precedente < 0) return max > 0 ? visibles.indexOf(max) : -1
  const garde = Math.min(precedente, Math.max(visibles.length - 1, 0))
  if (max <= 0 || visibles[garde] === max) return garde
  return visibles.indexOf(max)
}

/** Les démos déjà passées restent sur leur état final : l'écran ne montre pas une démo revenue au début à côté de
 *  celle qui joue. Aucune démo active (-1) : toutes au repos. */
export function etatDemo(i: number, actif: number): EtatDemo {
  if (i < actif) return 'fin'
  return i === actif ? 'joue' : 'repos'
}

/** Jour court et heure sur 24 h dans la langue donnée : « jeu. 18:23 », « Thu 18:23 ». */
export function libelleProgramme(date: Date, langue: string): string {
  return new Intl.DateTimeFormat(langue, { weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date)
}

/** Début du texte tapé après `ms` millisecondes, une lettre toutes les `msParLettre`. Par caractère (Array.from) :
 *  une lettre hors du plan de base n'est jamais coupée en deux. */
export function texteTape(texte: string, ms: number, msParLettre: number): string {
  const lettres = Array.from(texte)
  const n = Math.min(lettres.length, Math.max(0, Math.floor(ms / msParLettre)))
  return lettres.slice(0, n).join('')
}
