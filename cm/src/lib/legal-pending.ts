import { useEffect, useState } from 'react'
import { acceptLegal, getLegalPending, type PendingLegal } from './admin-public-api'

// Versions à accepter, partagées par le bandeau et les pages légales (bouton J'accepte en bas du texte).
let cache: PendingLegal[] | null = null
const listeners = new Set<(p: PendingLegal[]) => void>()
const publish = (p: PendingLegal[]) => { cache = p; listeners.forEach(fn => fn(p)) }

/** `fresh` : relire (le bandeau, à chaque ouverture de l'application) ; sinon la dernière lecture suffit. */
export function useLegalPending(fresh = false): [PendingLegal[], (ids: number[]) => Promise<void>] {
  const [pending, setPending] = useState<PendingLegal[]>(fresh ? [] : cache || [])
  useEffect(() => {
    listeners.add(setPending)
    if (fresh || cache === null) getLegalPending().then(r => publish(r.pending)).catch(() => {})
    return () => { listeners.delete(setPending) }
  }, [fresh])
  const accept = async (ids: number[]) => { publish((await acceptLegal(ids)).pending) }
  return [pending, accept]
}
