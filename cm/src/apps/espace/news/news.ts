// « Quoi de neuf » : nombre de nouveautés pas encore vues (pastille de la ligne du menu de l'avatar). Lu à
// l'ouverture de l'application puis à chaque retour sur l'onglet ; remis à zéro quand la page /quoi-de-neuf s'ouvre.
import { useEffect, useState } from 'react'
import { getNewsUnseen } from '../../../lib/admin-public-api'
import { WHATS_NEW_ENABLED } from '../../../lib/features'

let unseen = 0
const listeners = new Set<(n: number) => void>()
const set = (n: number) => { unseen = n; listeners.forEach(fn => fn(n)) }

function load() {
  if (!WHATS_NEW_ENABLED || document.hidden) return
  getNewsUnseen().then(r => set(r.unseen)).catch(() => {})
}

/** La page est ouverte : plus rien de nouveau (l'API est prévenue par la page). */
export const clearNewsUnseen = () => set(0)

export function useNewsUnseen(): number {
  const [n, setN] = useState(unseen)
  useEffect(() => {
    listeners.add(setN)
    load()
    document.addEventListener('visibilitychange', load)
    return () => { listeners.delete(setN); document.removeEventListener('visibilitychange', load) }
  }, [])
  return n
}
