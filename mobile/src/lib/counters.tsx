// Compteurs de l'en-tête (pastille de la cloche, vidéos à valider, nouveautés, invitations reçues) : UN seul
// relevé pour toute l'app, monté une fois sous la session. Avant, chaque onglet visité gardait son propre en-tête
// et sa propre minuterie (deux appels par minute et par onglet, plus une rafale à chaque retour dans l'app).
// Relu toutes les 60 s quand l'app est au premier plan, au retour dedans, à chaque notification reçue ou lue.
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { AppState } from 'react-native'
import { getNotifications, getDraftCount, getProposalCount } from './api'
import { loadNews, useNewsUnseen } from './news'
import { onNotificationsRead } from './notifBus'
import { onNotification } from './push'
import { useSession } from './session'
import { useChanged } from './hooks'

type Counters = { unread: number; drafts: number; news: number; refresh: () => void }
const Ctx = createContext<Counters>({ unread: 0, drafts: 0, news: 0, refresh: () => {} })

/** Badge « Brouillons » : mes brouillons + propositions du Drive (un serveur sans GET /drafts/count : 0 brouillon). */
async function draftsTotal(scope: Parameters<typeof getProposalCount>[0]): Promise<number> {
  const [p, d] = await Promise.all([getProposalCount(scope).then(r => r.open).catch(() => 0), getDraftCount(scope).then(r => r.n).catch(() => 0)])
  return p + d
}

export function CountersProvider({ children }: { children: ReactNode }) {
  const { me, scope, reloadInvitations } = useSession()
  const [unread, setUnread] = useState(0)
  const [drafts, setDrafts] = useState(0)
  const news = useNewsUnseen().unseen
  const live = useRef({ scope, reloadInvitations })
  useLayoutEffect(() => { live.current = { scope, reloadInvitations } })
  const load = useCallback(() => {
    if (!me || AppState.currentState !== 'active') return
    getNotifications().then(r => setUnread(r.unread)).catch(() => {})
    draftsTotal(live.current.scope).then(setDrafts).catch(() => {})
    live.current.reloadInvitations().catch(() => {})
    loadNews()
  }, [me])
  const meChanged = useChanged(me, load)
  if (meChanged && !me) { setUnread(0); setDrafts(0) }
  useEffect(() => {
    if (!me) return
    load()
    const timer = setInterval(load, 60000)
    const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
    const notif = onNotification(load)
    const seen = onNotificationsRead(load)
    return () => { clearInterval(timer); app.remove(); notif.remove(); seen() }
  }, [me, load])
  // Autre sélection (« Afficher ») : le nombre de vidéos à valider change.
  useEffect(() => { if (me) draftsTotal(scope).then(setDrafts).catch(() => {}) }, [me, scope])
  return <Ctx.Provider value={{ unread, drafts, news, refresh: load }}>{children}</Ctx.Provider>
}

export const useCounters = () => useContext(Ctx)
