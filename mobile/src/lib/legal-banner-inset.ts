// Hauteur du bandeau des textes légaux, que les listes d'onglet laissent libre en bas.
import { useSyncExternalStore } from 'react'

// Hauteur occupée au-dessus de la barre des onglets (0 sans bandeau).
let inset = 0
const insetSubs = new Set<(n: number) => void>()
export const setInset = (n: number) => { if (n !== inset) { inset = n; insetSubs.forEach(fn => fn(n)) } }
const subscribeInset = (fn: () => void) => { insetSubs.add(fn); return () => { insetSubs.delete(fn) } }
const insetNow = () => inset

/** Espace à ajouter en bas d'une liste d'onglet tant que le bandeau est affiché. */
export function useLegalBannerInset(): number {
  return useSyncExternalStore(subscribeInset, insetNow)
}
