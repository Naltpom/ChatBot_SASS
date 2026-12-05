// Commentaires non lus de Community (pastille de la Boîte, point et nombre du lanceur) : commentaires à traiter +
// messages privés non lus, sans les types ni les comptes dont les notifications sont coupées sur ce téléphone
// (Réglages, page Comptes). Un seul relevé pour tous les écrans qui l'affichent : la barre et le lanceur de chaque
// en-tête d'onglet le lisent sans requête de plus.
import { useSyncExternalStore } from 'react'
import { AppState } from 'react-native'
import { getUnread } from './api'
import { getPush, onNotification } from './push'
import { FEATURES } from './features'
import { sharedCount } from './unread-store'

async function mutedKeys(): Promise<string[]> {
  try {
    const p = (await getPush()).prefs as Record<string, boolean | undefined>
    return Object.entries(p).filter(([k, v]) => v === false && (k === 'comments' || k === 'messages' || /:(comments|messages)$/.test(k))).map(([k]) => k)
  } catch { return [] }
}

function start(set: (n: number) => void): () => void {
  let alive = true
  const load = async () => {
    if (AppState.currentState !== 'active') return
    try { const r = await getUnread(await mutedKeys()); if (alive) set(r.total) } catch { /* hors ligne : on garde le dernier */ }
  }
  load()
  const timer = setInterval(load, 60000)
  const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
  const notif = onNotification(() => { load() })
  return () => { alive = false; clearInterval(timer); app.remove(); notif.remove() }
}

const store = sharedCount(start, () => FEATURES.comments)

export const useUnread = (): number => useSyncExternalStore(store.subscribe, store.get)
