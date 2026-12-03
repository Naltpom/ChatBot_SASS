// Compte partagé avec chapote.fr : la session est le cookie httpOnly posé par l'API.
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, getConfig, getMe, logout as apiLogout, logoutAll as apiLogoutAll, type Me } from './api'

interface AuthCtx {
  me: Me | null
  ready: boolean
  googleClientId: string | null
  refresh: () => Promise<void>
  signOut: () => Promise<void>
  /** « Se déconnecter de partout » : ce site + les sessions de ce navigateur sur chapote.fr et cm. Lève l'erreur si l'API refuse. */
  signOutAll: () => Promise<void>
}

const Ctx = createContext<AuthCtx>({ me: null, ready: false, googleClientId: null, refresh: async () => {}, signOut: async () => {}, signOutAll: async () => {} })

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [ready, setReady] = useState(false)
  const [googleClientId, setGoogle] = useState<string | null>(null)
  const refresh = useCallback(async () => {
    try { setMe(await getMe()) } catch { setMe(null) } finally { setReady(true) }
  }, [])
  useEffect(() => {
    refresh()
    getConfig().then(c => setGoogle(c.google_client_id)).catch(() => {})
  }, [refresh])
  const signOut = async () => { try { await apiLogout() } finally { setMe(null) } }
  const signOutAll = async () => {
    try { await apiLogoutAll() }
    catch (e) { if ((e as ApiError).status !== 401) throw e }   // 401 : déjà déconnecté ici
    setMe(null)
  }
  return <Ctx.Provider value={{ me, ready, googleClientId, refresh, signOut, signOutAll }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
