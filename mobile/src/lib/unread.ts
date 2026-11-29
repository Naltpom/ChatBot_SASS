// Compteur de l'onglet Commentaires : commentaires à traiter + messages privés non lus, sans les types ni
// les comptes dont les notifications sont coupées sur ce téléphone (Réglages, page Comptes).
import { useEffect, useState } from 'react'
import { AppState } from 'react-native'
import { getUnread } from './api'
import { getPush, onNotification } from './push'
import { FEATURES } from './features'

async function mutedKeys(): Promise<string[]> {
  try {
    const p = (await getPush()).prefs as Record<string, boolean | undefined>
    return Object.entries(p).filter(([k, v]) => v === false && (k === 'comments' || k === 'messages' || /:(comments|messages)$/.test(k))).map(([k]) => k)
  } catch { return [] }
}

export function useUnread(): number {
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!FEATURES.comments) return
    let alive = true
    const load = async () => {
      if (AppState.currentState !== 'active') return
      try { const r = await getUnread(await mutedKeys()); if (alive) setN(r.total) } catch { /* hors ligne : on garde le dernier */ }
    }
    load()
    const timer = setInterval(load, 60000)
    const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
    const notif = onNotification(() => { load() })
    return () => { alive = false; clearInterval(timer); app.remove(); notif.remove() }
  }, [])
  return n
}
