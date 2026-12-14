// Vidéo passée au formulaire « Nouvelle publication » par une autre page (Proto Cut : bouton « Programmer » d'un clip) :
// gardée en mémoire le temps de la navigation, reprise une fois par le formulaire (apps/content/composer/ComposerPage.tsx, ?depuis=…).
// `ref` : référence de la publication (`ref` de l'API), qui relie la publication principale au clip.
export interface Handoff { file: File; preview: string; title: string; caption: string; ref?: string }
let pending: Handoff | null = null

export function giveToComposer(h: Handoff): void { pending = h }

export function peekHandoff(): Handoff | null { return pending }

export function takeFromHandoff(): Handoff | null {
  const h = pending
  pending = null
  return h
}
