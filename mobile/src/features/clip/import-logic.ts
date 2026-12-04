// Import d'une vidéo du téléphone vers Clip Maker par morceaux (POST /uploads → PUT /uploads/{uid}?offset= ; reprise
// par GET /uploads/{uid}). Décide, après chaque réponse, du prochain pas : envoyer un morceau, attendre le serveur,
// relire l'octet reçu, finir ou abandonner. Pur (testé avec Node).
import { IMPORT_MAX_FAILS, importRetryDelay } from '../../core/clip.ts'

export interface ImportState {
  size: number
  /** Taille d'un morceau donnée par le serveur. */
  chunk: number
  /** Prochain octet à envoyer (= octets reçus par le serveur). */
  offset: number
  /** Échecs d'affilée depuis le dernier morceau accepté. */
  fails: number
}

export type ImportEvent =
  /** Morceau accepté ; `received` : octets reçus selon la réponse du serveur. */
  | { kind: 'sent'; received: number }
  /** Octets reçus relus (GET /uploads/{uid}), aussi après une re-vérification. */
  | { kind: 'state'; received: number }
  /** Envoi ou relecture en échec ; `status` 0 = réseau. */
  | { kind: 'failed'; status: number }

/** `short` : le fichier s'arrête avant la taille annoncée, un envoi n'avance plus. */
export type AbortReason = 'gone' | 'refused' | 'fails' | 'short'

export type ImportAction =
  | { kind: 'send'; offset: number; length: number }
  | { kind: 'wait'; ms: number }
  | { kind: 'read' }
  | { kind: 'done' }
  | { kind: 'abort'; reason: AbortReason }

/** Morceau qui commence à `offset` (le dernier est plus court). */
export function chunkAt(offset: number, size: number, chunk: number): { offset: number; length: number } {
  const from = Math.min(Math.max(0, offset), size)
  return { offset: from, length: Math.max(0, Math.min(Math.max(1, chunk), size - from)) }
}

const sendOrDone = (s: ImportState): ImportAction =>
  s.offset >= s.size ? { kind: 'done' } : { kind: 'send', ...chunkAt(s.offset, s.size, s.chunk) }

export function startImport(size: number, chunk: number): { state: ImportState; action: ImportAction } {
  const state = { size, chunk, offset: 0, fails: 0 }
  return { state, action: sendOrDone(state) }
}

/** Le serveur ne reviendra pas sur ce refus : import inconnu (404), trop gros (413), ou autre refus du client. */
const fatal = (status: number): AbortReason | null => {
  if (status === 404) return 'gone'
  if (status === 0 || status === 408 || status === 409 || status === 429 || status >= 500) return null
  return 'refused'
}

export function nextStep(s: ImportState, e: ImportEvent): { state: ImportState; action: ImportAction } {
  // Le serveur rend offset + octets reçus : un morceau accepté sans avancer était vide, le renvoyer bouclerait.
  if (e.kind === 'sent' && e.received <= s.offset && s.offset < s.size) return { state: s, action: { kind: 'abort', reason: 'short' } }
  if (e.kind === 'sent' || e.kind === 'state') {
    const received = Math.min(Math.max(0, e.received), s.size)
    const state = { ...s, offset: received, fails: e.kind === 'sent' ? 0 : s.fails }
    return { state, action: sendOrDone(state) }
  }
  const reason = fatal(e.status)
  if (reason) return { state: s, action: { kind: 'abort', reason } }
  const fails = s.fails + 1
  const state = { ...s, fails }
  if (fails >= IMPORT_MAX_FAILS) return { state, action: { kind: 'abort', reason: 'fails' } }
  // 409 : le serveur n'a pas reçu le morceau d'avant ; il répond, inutile d'attendre avant de relire.
  if (e.status === 409) return { state, action: { kind: 'read' } }
  return { state, action: { kind: 'wait', ms: importRetryDelay(fails) } }
}
