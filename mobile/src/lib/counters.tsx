// Compteurs de l'en-tête (pastille de la cloche, vidéos à valider, nouveautés, invitations reçues) : UN seul
// relevé pour toute l'app, monté une fois sous la session. Avant, chaque onglet visité gardait son propre en-tête
// et sa propre minuterie (deux appels par minute et par onglet, plus une rafale à chaque retour dans l'app).
// Relu toutes les 60 s quand l'app est au premier plan, au retour dedans, à chaque notification reçue ou lue.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { AppState } from 'react-native'
import { getNotifications, getProposalCount } from './api'
import { loadNews, useNewsUnseen } from './news'
import { onNotificationsRead } from './notifBus'
import { onNotification } from './push'
import { useSession } from './session'

type Counters = { unread: number; drafts: number; news: number; refresh: () => void }
const Ctx = createContext<Counters>({ unread: 0, drafts: 0, news: 0, refresh: () => {} })

export function CountersProvider({ children }: { children: ReactNode }) {
  const { me, scope, reloadInvitations } = useSession()
  const [unread, setUnread] = useState(0)
  const [drafts, setDrafts] = useState(0)
  const news = useNewsUnseen()
  const live = useRef({ scope, reloadInvitations })
  live.current = { scope, reloadInvitations }
  const load = useCallback(() => {
    if (!me || AppState.currentState !== 'active') return
    getNotifications().then(r => setUnread(r.unread)).catch(() => {})
    getProposalCount(live.current.scope).then(r => setDrafts(r.open)).catch(() => {})
    live.current.reloadInvitations().catch(() => {})
    loadNews()
  }, [me])
  useEffect(() => {
    if (!me) { setUnread(0); setDrafts(0); return }
    load()
    const timer = setInterval(load, 60000)
    const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
    const notif = onNotification(load)
    const seen = onNotificationsRead(load)
    return () => { clearInterval(timer); app.remove(); notif.remove(); seen() }
  }, [me, load])
  // Autre sélection (« Afficher ») : le nombre de vidéos à valider change.
  useEffect(() => { if (me) getProposalCount(scope).then(r => setDrafts(r.open)).catch(() => {}) }, [me, scope])
  return <Ctx.Provider value={{ unread, drafts, news, refresh: load }}>{children}</Ctx.Provider>
}

export const useCounters = () => useContext(Ctx)
