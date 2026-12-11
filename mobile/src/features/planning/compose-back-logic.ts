// Retour arrière dans le compositeur (flèche d'en-tête, geste iOS, touche Android).

export type BackChoice = 'previous' | 'ask' | 'leave'

export interface BackState {
  step: 1 | 2 | 3
  /** Envoi en cours : l'étape reste affichée jusqu'à la fin. */
  sending: boolean
  hasContent: boolean
  /** La question « pourquoi quitter » est déjà ouverte. */
  asking: boolean
  /** Sortie voulue : publication ou brouillon envoyés. */
  done: boolean
  /** Navigation imposée (remplacement ou remise à zéro de la pile, comme la redirection vers la connexion) : ce n'est pas un retour. */
  forced: boolean
}

/** `previous` : revenir d'une étape sans quitter ; `ask` : poser la question avant de quitter ; `leave` : laisser partir. */
export function backChoice(s: BackState): BackChoice {
  if (s.done || s.forced) return 'leave'
  if (s.step > 1 && !s.sending) return 'previous'
  if (s.asking || !s.hasContent) return 'leave'
  return 'ask'
}

export interface ComposeContent {
  video: unknown
  asset: unknown
  image: unknown
  sound: unknown
  items: readonly unknown[]
  attachment?: unknown
  title: string
  caption: string
}

export const composeHasContent = (c: ComposeContent): boolean =>
  Boolean(c.video || c.asset || c.image || c.sound || c.items.length || c.attachment || c.title.trim() || c.caption.trim())

export const FEEDBACK_ASKED_KEY = 'cm.feedback.asked'
export const FEEDBACK_EVERY_MS = 7 * 864e5

/** `lastAsked` : horodatage en millisecondes gardé sous `FEEDBACK_ASKED_KEY`, ou null. */
export function feedbackDue(lastAsked: string | null, now: number): boolean {
  if (!lastAsked) return true
  const at = Number(lastAsked)
  return !Number.isFinite(at) || now - at >= FEEDBACK_EVERY_MS
}
