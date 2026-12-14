// Session de l'app (même rôle que cm/src/lib/session.tsx) : utilisateur, groupes de comptes ou compte affichés,
// configuration. Une personne = un tiroir (fusion du 01/12/2026, docs/CM_FUSION_SPEC.md) : `org_id` null = le mien,
// -N = celui de la personne N qui me partage des groupes. Le choix affiché est gardé sur le téléphone.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AppState } from 'react-native'
import {
  getAccounts, getAllGroups, getCapabilities, getConfig, getGroups, getInvitations, getLaunchMe, getLaunchStatus, getMe, getSpaces,
  type Account, type Capability, type Config, type Group, type Invitation, type LaunchMe, type LaunchStatus, type Me, type Scope, type Space,
} from './api'
import { loadDevice, onAccessChange, onSignedOut } from './http'
import { logout as authLogout } from './auth'
import { t } from './i18n'
import { ownerName } from '../core/socle/spaces.ts'
import { errorInfo, normalizeSel, selectionDrawer } from './session-logic'
import { useChanged } from './hooks'

interface SessionCtx {
  me: Me | null
  ready: boolean
  /** Lancement (bêta privée, maintenance) : état public, lu aussi sans être connecté. */
  launchStatus: LaunchStatus | null
  /** Mon accès pendant la bêta privée ; `access` ≠ 'ok' : l'app est fermée (liste d'attente ou maintenance). */
  launch: LaunchMe | null
  /** Relit mon accès : l'état relu, ou null si la lecture a échoué (état connu gardé). */
  reloadLaunch: () => Promise<LaunchMe | null>
  config: Config | null
  /** Mon tiroir (`org_id: null`, avec mon Drive) puis un par personne qui me partage des groupes (`org_id: -N`). */
  spaces: Space[]
  /** Tiroir des écritures (bibliothèque, mots-clés…) : celui du compte ou des groupes choisis, sinon le mien. */
  org: number | null
  /** Tous les groupes visibles (les miens + ceux partagés avec moi), avec leur tiroir. */
  groups: (Group & { org_id: number | null })[]
  group: Group | null
  setGroup: (id: number | null) => void
  account: string | null
  setAccount: (key: string | null) => void
  /** Tous mes comptes + ceux des groupes partagés avec moi (org_id, owner, mine, groups, role). */
  accounts: Account[]
  /** Sélection affichée : ['all'], des groupes ('group:3'), ou un compte ('acc:tiktok:7'). */
  sel: string[]
  setSel: (sel: string[]) => void
  caps: Capabilities | null
  invitations: Invitation[]
  /** Invitations reçues relues (Partage à l'ouverture, renvoi d'une notification, compteurs de l'en-tête). */
  reloadInvitations: () => Promise<void>
  reloadGroups: () => Promise<void>
  /** Tiroir d'un compte (pour agir sur un élément vu dans « Tous ») ; à défaut le tiroir courant. */
  orgOf: (platform: string, id: number) => number | null
  /** Nom du propriétaire d'un groupe ou d'un compte qui n'est pas à moi (« Nathan »), sinon null. */
  ownerOf: (x: { org_id?: number | null; owner_name?: string | null }) => string | null
  scope: Scope
  refresh: () => Promise<void>
  signedIn: (me: Me) => void
  signOut: () => Promise<void>
}

type Capabilities = { can_publish_any: boolean; accounts: Capability[] }
const Ctx = createContext<SessionCtx | null>(null)
// Choix en haut à gauche (groupes, compte) : gardé par personne, jamais repris d'un autre compte.
const selKey = (userId: number) => `cm.sel.${userId}`
/** Jeton d'un groupe dans `scope` : toujours `group:G` (le serveur trouve son tiroir). */
export const groupToken = (g: { id: number }) => `group:${g.id}`

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [ready, setReady] = useState(false)
  const [launch, setLaunch] = useState<LaunchMe | null>(null)
  const [launchStatus, setLaunchStatus] = useState<LaunchStatus | null>(null)
  const [config, setConfig] = useState<Config | null>(null)
  const [spaces, setSpaces] = useState<Space[]>([])
  const [groups, setGroups] = useState<(Group & { org_id: number | null })[]>([])
  const [accounts, setAccounts] = useState<Account[]>([])
  const [caps, setCaps] = useState<Capabilities | null>(null)
  const [invitations, setInvitations] = useState<Invitation[]>([])
  const [sel, setSelState] = useState<string[]>(['all'])
  const loaded = useRef(false)
  const selFor = useRef<number | null>(null)

  const refresh = useCallback(() => {
    let device: Promise<string | null> | null = null
    if (!loaded.current) {
      loaded.current = true
      AsyncStorage.removeItem('cm.sel').catch(() => {})       // choix commun aux comptes, jamais relu
      device = loadDevice()
    }
    return (device ? device.then(ok => (ok ? getMe() : null)) : getMe()).then(async m => {
      if (!m) { setMe(null); return }
      if (selFor.current !== m.id) {
        // Autre personne (ou premier chargement) : son propre choix, sinon « Tous ».
        selFor.current = m.id
        const raw = await AsyncStorage.getItem(selKey(m.id)).catch(() => null)
        let next = ['all']
        try { const v = raw ? JSON.parse(raw) : null; if (Array.isArray(v) && v.length) next = normalizeSel(v) } catch { /* illisible */ }
        setSelState(next)
      }
      const l = await getLaunchMe().catch(() => null)
      setLaunch(l)
      if (l) setLaunchStatus({ available: l.available, maintenance: l.maintenance, maintenance_end: l.maintenance_end })
      setMe(m)
      if (l && (l.access === 'waitlist' || l.access === 'maintenance')) return   // app fermée : rien d'autre à lire
      const [c, s] = await Promise.all([getConfig(), getSpaces()])
      setConfig(c)
      setSpaces(s)
      getCapabilities().then(setCaps).catch(() => setCaps(null))
      getInvitations().then(setInvitations).catch(() => setInvitations([]))
    }).catch(e => {
      if (errorInfo(e).status === 401) setMe(null)
    }).finally(() => {
      setReady(true)
    })
  }, [])

  const reloadInvitations = useCallback(async () => {
    if (!me) return
    try { setInvitations(await getInvitations()) } catch { /* liste précédente gardée */ }
  }, [me])

  const reloadLaunch = useCallback(async (): Promise<LaunchMe | null> => {
    try {
      const l = await getLaunchMe()
      setLaunchStatus({ available: l.available, maintenance: l.maintenance, maintenance_end: l.maintenance_end })
      if (l.access === 'ok' && (launch?.access === 'waitlist' || launch?.access === 'maintenance')) { setLaunch(l); await refresh(); return l }   // accès ouvert : l'app se charge
      setLaunch(l)
      return l
    } catch { return null /* garde l'état connu */ }
  }, [launch, refresh])
  // Une route a répondu « liste d'attente » ou « maintenance » : on relit l'état (une fois par rafale).
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    const off = onAccessChange(() => { if (timer) clearTimeout(timer); timer = setTimeout(() => { refresh() }, 200) })
    return () => { off(); if (timer) clearTimeout(timer) }
  }, [refresh])
  useEffect(() => { getLaunchStatus().then(st => setLaunchStatus(cur => cur ?? st)).catch(() => {}) }, [])

  const blocked = launch?.access === 'waitlist' || launch?.access === 'maintenance'
  const readGroups = useCallback(() => Promise.all([
    getAllGroups().catch(() => Promise.all(spaces.map(sp => getGroups(sp.org_id).then(gs => gs.map(g => ({ ...g, org_id: g.org_id ?? sp.org_id }))).catch(() => []))).then(l => l.flat())),
    getAccounts({ org: null, group: null, sel: ['all'] }).catch(() => [] as Account[]),
  ]).then(([lists, a]) => {
    const all = lists
    // Espaces pas encore relus (démarrage) : on ne juge pas la sélection, elle sera revue avec la liste.
    setGroups(all)
    setAccounts(a)
    // Sélection qui ne correspond plus à rien (groupe supprimé, partage retiré) : retour à « Tous ».
    setSelState(cur => {
      const ok = cur.every(t => t === 'all'
        || all.some(g => groupToken(g) === t) || (t.startsWith('acc:') && a.some(x => `acc:${x.platform}:${x.id}` === t)))
      return ok ? cur : ['all']
    })
  }).catch(() => { setGroups([]) }), [spaces])
  const reloadGroups = useCallback(async () => {
    if (!me || blocked) { setGroups([]); setAccounts([]); return }
    await readGroups()
  }, [me, blocked, readGroups])

  useEffect(() => { refresh() }, [refresh])
  const groupsInputsChanged = useChanged(me, spaces, blocked)
  if (groupsInputsChanged && (!me || blocked)) { setGroups([]); setAccounts([]) }
  useEffect(() => { if (me && !blocked) readGroups() }, [me, blocked, readGroups])
  // Déconnexion : rien du compte précédent ne doit rester (choix, espaces, groupes, comptes, lectures en mémoire).
  const forget = useCallback(() => {
    clearCache(); selFor.current = null
    setSelState(['all']); setSpaces([]); setGroups([]); setAccounts([]); setCaps(null); setInvitations([])
    setLaunch(null)
    setMe(null)
  }, [])
  useEffect(() => onSignedOut(forget), [forget])
  useEffect(() => {
    const sub = AppState.addEventListener('change', st => { if (st === 'active' && me) { refresh() } })
    return () => sub.remove()
  }, [me, refresh])

  const setSel = (v: string[]) => {
    const next = v.length ? v : ['all']
    setSelState(next)
    if (me) AsyncStorage.setItem(selKey(me.id), JSON.stringify(next)).catch(() => {})
  }
  const setGroup = (id: number | null) => {
    const g = id == null ? null : groups.find(x => x.id === id)
    setSel(g ? [groupToken(g)] : ['all'])
  }
  const setAccount = (key: string | null) => setSel(key ? [`acc:${key}`] : ['all'])
  const signedIn = (m: Me) => { if (selFor.current !== m.id) forget(); setMe(m); setReady(false); refresh() }
  const signOut = async () => { await authLogout(); forget() }

  // Compatibilité avec les écrans : un seul groupe / un seul compte choisi.
  const account = sel.length === 1 && sel[0].startsWith('acc:') ? sel[0].slice(4) : null
  const group = sel.length === 1 ? groups.find(g => groupToken(g) === sel[0]) || null : null
  // Tiroir des écritures : celui du compte ou des groupes choisis s'ils sont dans un même tiroir, sinon le mien.
  const org = useMemo(() => selectionDrawer(sel, accounts, groups), [sel, accounts, groups])
  const scope = useMemo<Scope>(() => ({ org: null, group: null, account: null, sel }), [sel])
  const orgOf = useCallback((platform: string, id: number) => {
    const a = accounts.find(x => x.platform === platform && x.id === id)
    return a && a.org_id !== undefined ? a.org_id : org
  }, [accounts, org])
  const ownerOf = useCallback((x: { org_id?: number | null; owner_name?: string | null }) => {
    if (x.org_id == null) return null
    if (x.owner_name) return x.owner_name
    const sp = spaces.find(s => s.org_id === x.org_id)
    if (sp) return ownerName(sp)
    return accounts.find(a => a.org_id === x.org_id && a.mine === false)?.owner || null
  }, [spaces, accounts])

  return (
    <Ctx.Provider value={{ me, ready, launch, launchStatus, reloadLaunch, config, spaces, org, groups, group, setGroup,
      account, setAccount, accounts, sel, setSel, caps, invitations, reloadInvitations, reloadGroups, orgOf, ownerOf, scope, refresh, signedIn, signOut }}>
      {children}
    </Ctx.Provider>
  )
}

export function useSession(): SessionCtx {
  const c = useContext(Ctx)
  if (!c) throw new Error('SessionProvider manquant')
  return c
}

// Cache mémoire des lectures : un écran revisité s'affiche aussitôt, puis se met à jour.
const cache = new Map<string, unknown>()
export const clearCache = () => cache.clear()

/** Charge une ressource liée au périmètre courant ; `reload()` la relit (tirer pour actualiser). */
export function useLoad<T>(fn: (scope: Scope) => Promise<T>, deps: unknown[] = [], key = '') {
  const { scope, me } = useSession()
  // La personne fait partie de la clé : jamais les données d'un autre compte, même en mémoire.
  const k = `${me?.id ?? 0}|${key || fn.toString()}|${JSON.stringify(scope)}|${JSON.stringify(deps)}`
  const [data, setData] = useState<T | null>(() => (cache.get(k) as T) ?? null)
  const who = useRef(me?.id)
  if (who.current !== me?.id) { who.current = me?.id; if (data !== null) setData(null) }
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  const keyChanged = useChanged(k, tick, me)
  if (keyChanged && me) {
    setLoading(true)
    if (cache.has(k)) setData(cache.get(k) as T)
  }
  useEffect(() => {
    if (!me) return
    let alive = true
    fn(scope).then(d => { cache.set(k, d); if (alive) { setData(d); setError(null) } })
      .catch(e => { if (alive) setError(e?.message || t('Erreur')) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [k, tick, me]) // eslint-disable-line react-hooks/exhaustive-deps -- fn, recréée à chaque rendu, est identifiée par key (ou son texte) et scope par son JSON, dans la clé k comparée par valeur
  return { data, error, loading, reload: () => setTick(t => t + 1), setData }
}

/** Rôle cm dans le tiroir courant (le mien = admin ; celui d'une autre personne : plafonné à « Peut publier » par
 *  le serveur) et ce qu'il permet. */
export function useRole() {
  const { spaces, org, caps } = useSession()
  const role = spaces.find(s => s.org_id === org)?.cm_role || 'admin'
  // Publier : au moins un compte où j'ai « Peut publier » ou « Admin » (droits par compte, docs §10).
  const canEdit = caps ? caps.can_publish_any : role !== 'viewer'
  return { role, canEdit, canAdmin: role === 'admin' }
}
