// File de la reconnexion en lot (core/apps/espace/accounts/reconnect.ts), gardée dans sessionStorage : elle survit aux allers-retours
// chez la plateforme dans le même onglet, et disparaît avec lui. Stockage bloqué (navigation privée stricte) : la
// reconnexion en lot s'arrête simplement au premier retour.
import { parseQueue, RECONNECT_KEY, type ReconnectQueue } from '../../../core/apps/espace/accounts/reconnect.ts'

export function loadQueue(now = Date.now()): ReconnectQueue | null {
  try { return parseQueue(window.sessionStorage.getItem(RECONNECT_KEY), now) } catch { return null }
}

export function saveQueue(q: ReconnectQueue | null): void {
  try {
    if (q) window.sessionStorage.setItem(RECONNECT_KEY, JSON.stringify(q))
    else window.sessionStorage.removeItem(RECONNECT_KEY)
  } catch { /* stockage indisponible */ }
}
