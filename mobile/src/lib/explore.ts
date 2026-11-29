// « Explorer d'abord » : une personne sans aucun compte connecté peut regarder l'app au lieu d'être renvoyée à
// l'écran d'accueil à chaque ouverture. Choix retenu par personne sur ce téléphone (AsyncStorage).
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useEffect, useState } from 'react'

const key = (userId: number) => `cm.explore.${userId}`
const listeners = new Set<() => void>()

export async function setExplored(userId: number): Promise<void> {
  await AsyncStorage.setItem(key(userId), '1').catch(() => {})
  listeners.forEach(f => f())
}

/** true / false une fois lu, null pendant la lecture (ne rien décider avant). */
export function useExplored(userId?: number): boolean | null {
  // La valeur est rattachée à la personne lue : après un changement de compte, rien n'est décidé avec celle d'avant.
  const [v, setV] = useState<{ id: number; on: boolean } | null>(null)
  useEffect(() => {
    if (!userId) return
    let alive = true
    const read = () => AsyncStorage.getItem(key(userId)).then(x => { if (alive) setV({ id: userId, on: x === '1' }) })
      .catch(() => { if (alive) setV({ id: userId, on: false }) })
    read()
    listeners.add(read)
    return () => { alive = false; listeners.delete(read) }
  }, [userId])
  if (!userId) return false
  return v && v.id === userId ? v.on : null
}
