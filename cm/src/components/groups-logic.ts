// Retour sur un groupe après la connexion d'un compte lancée depuis sa fiche (fiche du groupe → TikTok, Google,
// Instagram, Threads ou Facebook) : au retour (pages/Callback.tsx), on revient sur ce groupe dans Partage au lieu de
// la page Comptes. Drapeau de session (sessionStorage, propre au navigateur) ; sa lecture et sa durée (groupReturn,
// GROUP_CONNECT_TTL) sont communes avec l'app, comme toutes les règles du partage (core/sharing.ts).
import { groupReturn } from '../core/sharing.ts'

const GROUP_CONNECT = 'cm.partage.connect'

export function markGroupConnect(groupId: number, now = Date.now()): void {
  try { sessionStorage.setItem(GROUP_CONNECT, `${groupId}:${now}`) } catch { /* stockage indisponible */ }
}
/** Lu une seule fois (effacé), au retour de la connexion. */
export function takeGroupConnect(now = Date.now()): number | null {
  try { const v = sessionStorage.getItem(GROUP_CONNECT); sessionStorage.removeItem(GROUP_CONNECT); return groupReturn(v, now) }
  catch { return null }
}
