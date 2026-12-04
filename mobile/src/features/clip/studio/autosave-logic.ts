// Enregistrement automatique des brouillons du studio, sans interface : chaque modification augmente la révision locale ;
// un envoi porte la révision du moment où il part, et sa réponse ne vaut que pour elle (une modification faite pendant
// l'envoi reste à enregistrer).

export interface AutosaveState {
  /** Révision locale : une de plus à chaque modification. */
  rev: number
  /** Dernière révision confirmée par le serveur. */
  saved: number
  /** Révision en cours d'envoi. */
  sending: number | null
  /** Révision dont l'envoi a échoué. */
  failed: number | null
}

export type AutosaveEvent =
  | { type: 'edit' }
  | { type: 'send'; rev: number }
  | { type: 'ok'; rev: number }
  | { type: 'fail'; rev: number }

export const AUTOSAVE_START: AutosaveState = { rev: 0, saved: 0, sending: null, failed: null }

/** Délai entre la dernière modification et l'envoi. */
export const SAVE_DELAY_MS = 1000

export function autosave(s: AutosaveState, e: AutosaveEvent): AutosaveState {
  switch (e.type) {
    case 'edit': return { ...s, rev: s.rev + 1 }
    case 'send': return { ...s, sending: e.rev }
    case 'ok': return { ...s, saved: Math.max(s.saved, e.rev), sending: s.sending === e.rev ? null : s.sending, failed: s.failed != null && s.failed <= e.rev ? null : s.failed }
    case 'fail': return { ...s, sending: s.sending === e.rev ? null : s.sending, failed: e.rev }
  }
}

/** Il reste une modification à envoyer. */
export const needsSave = (s: AutosaveState): boolean => s.rev > s.saved

/** Un projet modifiable a une révision locale que le serveur n'a pas confirmée. */
export const hasUnsaved = (readOnly: boolean, rev: number, saved: number): boolean => !readOnly && rev > saved

/** Un envoi peut partir : rien en cours (deux envois en parallèle peuvent arriver au serveur dans le désordre) et il reste à envoyer. */
export const canSend = (s: AutosaveState): boolean => s.sending == null && s.rev > s.saved

export type SaveStatus = 'saved' | 'saving' | 'dirty' | 'error'

export function saveStatus(s: AutosaveState): SaveStatus {
  if (s.saved >= s.rev) return 'saved'
  if (s.sending === s.rev) return 'saving'
  if (s.failed === s.rev) return 'error'
  return 'dirty'
}

export const SAVE_LABEL: Record<SaveStatus, string> = {
  saved: 'Enregistré', saving: 'Enregistrement…', dirty: 'Modifié', error: 'Non enregistré',
}
