// Session (compte partagé avec chapote.fr : cookie httpOnly posé par l'API) et périmètre affiché.
// Une personne = un tiroir (fusion du 01/12/2026, docs/CM_FUSION_SPEC.md) : « Tous » = mes comptes + ceux des groupes
// partagés avec moi, ou quelques groupes, ou un seul compte. Gardé dans le navigateur.
// `org` est le tiroir « où agir » : celui du compte ou du groupe choisi (null = le mien, -N = celui de la personne N),
// sinon le mien. Chaque action sur un élément utilise le tiroir de son compte (`orgOf`). Règles : ./core/spaces.ts.
import { ownerName } from './core/spaces.ts'
import { appleWebClientId as readAppleWebClientId } from './core/sso.ts'
import { configUnavailable, replayAccess, sessionExpired, sessionOutcome } from './securite-logic'
import { createContext, useCallback, useContext, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  ALL, getAccounts, getCapabilities, getConfig, getGroups, getInvitations, getLaunchMe, getLaunchStatus, getMe, getSpaces,
  logout as apiLogout, logoutAll as apiLogoutAll, onSessionLost, publicConfig,
  type Account, type Capabilities, type CmRole, type Config, type Group, type Invitation, type LaunchMe, type LaunchStatus, type Me, type Scope, type Space,
} from './api'
import { getIdentity, type Identity } from './api/parcours'
import { t } from './i18n'
import { disablePush } from './webpush'
import { forgetGoogleAuto } from './components/GoogleButton'
import { useChanged } from './hooks'

const useClientLayoutEffect = typeof document === 'undefined' ? useEffect : useLayoutEffect

/** Session perdue en cours d'usage : la page de connexion l'explique (une fois). */
export const EXPIRED_KEY = 'cm.session-expired'

interface SessionCtx {
  me: Me | null
  ready: boolean
  /** Lancement (bêta privée, maintenance) : état public, lu aussi sans être connecté. */
  launchStatus: LaunchStatus | null
  /** Mon accès pendant la bêta privée (null tant que pas connecté). `access` ≠ 'ok' : l'app est fermée. */
  launch: LaunchMe | null
  /** Relit mon accès et mon formulaire bêta. */
  reloadLaunch: () => Promise<void>
  googleClientId: string | null
  /** Services ID Apple du site, null tant que la config publique n'est pas lue ou si Apple n'y est pas configuré. */
  appleWebClientId: string | null
  appUrl: string
  config: Config | null
  /** /api/cm/config illisible (réseau, panne, refus autre que 401) et aucune config connue : la coque affiche un
   *  message avec « Réessayer » à la place de la page. Une config déjà lue reste en place. */
  configError: boolean
  /** /api/auth/me illisible pour une autre raison qu'un 401, sans personne connectée : on ne sait pas si une session
   *  existe, ce n'est pas une déconnexion. */
  sessionError: boolean
  /** Mon tiroir (`org_id: null`, avec mon Drive) puis un par personne qui me partage des groupes (`org_id: -N`). */
  spaces: Space[]
  /** Tiroir où agir (voir en tête). */
  org: number | null
  /** Tous mes groupes (les miens et ceux partagés avec moi), chacun avec son `org_id`. */
  groups: Group[]
  /** Groupes affichés (vide = tous). */
  picked: number[]
  /** Le groupe affiché quand il n'y en a qu'un. */
  group: Group | null
  /** Affiche un seul groupe (null = Tous). */
  setGroup: (id: number | null) => void
  /** Ajoute ou retire un groupe des groupes affichés. */
  toggleGroup: (id: number) => void
  /** Un seul compte affiché ("tiktok:12"), ou null. Exclusif avec les groupes. */
  account: string | null
  setAccount: (key: string | null) => void
  reloadGroups: () => Promise<void>
  /** Tous mes comptes visibles (annotés : org_id, owner, mine, role). */
  accounts: Account[]
  /** Vrai une fois la liste des comptes lue (sinon « aucun compte » ne veut rien dire). */
  accountsReady: boolean
  caps: Capabilities | null
  /** Tiroir d'un compte (pour agir sur un de ses éléments). */
  orgOf: (platform: string, id: number) => number | null
  /** Mon rôle sur un compte. */
  roleOf: (platform: string, id: number) => CmRole
  /** Nom du propriétaire d'un groupe ou d'un compte qui n'est pas à moi (« de Nathan »), sinon null. */
  ownerOf: (x: { org_id?: number | null; owner_name?: string | null }) => string | null
  invitations: number
  /** Invitations reçues en attente (même lecture que le compteur) : /bienvenue et l'état « aucun compte ». */
  invitationList: Invitation[]
  /** Étape d'identité (nom, date de naissance, conditions) : null tant qu'elle n'est pas lue ou si le serveur ne la
   *  connaît pas. `blocked_until` : sous l'âge minimum, le site reste fermé (l'API répond 403 `age_blocked`). */
  identity: Identity | null
  setIdentity: (i: Identity) => void
  scope: Scope
  refresh: () => Promise<void>
  signOut: () => Promise<void>
  /** « Se déconnecter de partout » : ce site et les autres apps Chapote ouvertes dans ce navigateur, puis comme signOut. */
  signOutAll: () => Promise<void>
  /** Départ annoncé avant signOut (compte supprimé) : les 401 reçus d'ici là ne sont pas une « session expirée ».
   *  `false` le retire (suppression refusée). */
  expectSignOut: (on?: boolean) => void
}

const Ctx = createContext<SessionCtx | null>(null)
// « .v2 » (01/12/2026) : sélections gardées avant « Tous les comptes » remises à zéro une fois. Les numéros de
// groupes ne changent pas avec la fusion : la sélection reste valable.
const SEL_KEY = 'cm.sel.v2'
// Ancien « espace où agir » gardé par le navigateur : plus lu (mon tiroir par défaut), effacé une fois.
const OLD_HOME_KEYS = ['cm.org.v2', 'cm.org']
type Sel = { groups: number[]; account: string | null }

function readSel(): Sel {
  try {
    const v = JSON.parse(localStorage.getItem(SEL_KEY) || 'null')
    if (v && Array.isArray(v.groups)) return { groups: v.groups.filter((x: unknown) => typeof x === 'number'), account: typeof v.account === 'string' ? v.account : null }
  } catch { /* rien */ }
  return { groups: [], account: null }
}
function writeSel(v: Sel) {
  try { localStorage.setItem(SEL_KEY, JSON.stringify(v)) } catch { /* stockage indisponible */ }
}
function forgetOldHome() {
  try { for (const k of OLD_HOME_KEYS) localStorage.removeItem(k) } catch { /* stockage indisponible */ }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [ready, setReady] = useState(false)
  const [launch, setLaunch] = useState<LaunchMe | null>(null)
  const [launchStatus, setLaunchStatus] = useState<LaunchStatus | null>(null)
  const [googleClientId, setGoogle] = useState<string | null>(null)
  const [appleWebClientId, setAppleWebClientId] = useState<string | null>(null)
  const [appUrl, setAppUrl] = useState('https://chapote.fr')
  const [config, setConfig] = useState<Config | null>(null)
  const [spaces, setSpaces] = useState<Space[]>([])
  const [groups, setGroups] = useState<Group[]>([])
  const [accounts, setAccounts] = useState<Account[]>([])
  const [accountsReady, setAccountsReady] = useState(false)
  const [caps, setCaps] = useState<Capabilities | null>(null)
  const [invitationList, setInvitationList] = useState<Invitation[]>([])
  const invitations = invitationList.length
  const [sel, setSelState] = useState<Sel>(readSel)
  const setSel = (v: Sel) => { setSelState(v); writeSel(v) }

  const [identity, setIdentity] = useState<Identity | null>(null)
  const [configFailed, setConfigFailed] = useState(false)
  const [meFailed, setMeFailed] = useState(false)
  const leaving = useRef(false)
  const refreshing = useRef(0)
  const missedAccess = useRef<string | null>(null)

  // Seul un 401 déconnecte (même règle que l'app) : une autre erreur garde la personne, sa config et ses espaces.
  // `setMeFailed(false)` part avec `setMe(m)` : sinon, après « Réessayer », un rendu sans personne ni erreur
  // passerait par /connexion.
  const refresh = useCallback(() => {
    const signedOut = () => {
      setMe(null); setMeFailed(false); setLaunch(null)
      setConfig(null); setConfigFailed(false); setSpaces([])
    }
    const run = (replayed: boolean): Promise<void> => {
      refreshing.current += 1
      let read: string | null = null
      let signedIn = false
      return getMe()
        .then(async m => {
          signedIn = true
          leaving.current = false
          const l = await getLaunchMe().catch(() => null)
          read = l?.access ?? null
          setLaunch(l)
          if (l) setLaunchStatus({ available: l.available, maintenance: l.maintenance, maintenance_end: l.maintenance_end })
          // App fermée (liste d'attente, maintenance) ou compte provisoire d'un parcours d'inscription : rien d'autre à lire.
          if (l && (l.access === 'waitlist' || l.access === 'maintenance' || l.access === 'provisional')) { setMe(m); setMeFailed(false); return }
          // Identité lue avant le reste : sous l'âge minimum, l'API cm est fermée (403 age_blocked), la coquille montre
          // l'écran « s'ouvrira le … » au lieu de conclure à une session perdue. Serveur sans cette étape : null.
          const id = await getIdentity().catch(() => null)
          setIdentity(id)
          setMe(m)
          setMeFailed(false)
          if (id?.blocked_until) return
          const [c, sp] = await Promise.allSettled([getConfig(), getSpaces()])
          const o = sessionOutcome({ status: 'fulfilled', value: m }, c, sp)
          if (o.status !== 'signedIn') { signedIn = false; signedOut(); return }
          if (o.config) setConfig(o.config)
          setConfigFailed(o.configFailed)
          if (o.spaces) setSpaces(o.spaces)
        })
        .catch(e => {
          signedIn = false
          if (sessionOutcome({ status: 'rejected', reason: e }).status === 'signedOut') signedOut()
          else setMeFailed(true)
        })
        .finally(() => {
          refreshing.current -= 1
          setReady(true)
        })
        .then(() => {
          if (refreshing.current > 0) return
          const missed = missedAccess.current
          missedAccess.current = null
          if (signedIn && replayAccess(missed, read, replayed)) return run(true)
        })
    }
    return run(false)
  }, [])

  const reloadLaunch = useCallback(async () => {
    try {
      const l = await getLaunchMe()
      const opened = (launch?.access === 'waitlist' || launch?.access === 'maintenance') && l.access === 'ok'
      setLaunch(l)
      setLaunchStatus({ available: l.available, maintenance: l.maintenance, maintenance_end: l.maintenance_end })
      if (opened) await refresh()                  // accès ouvert entre-temps : l'app se charge
    } catch { /* garde l'état connu */ }
  }, [launch, refresh])

  // Une route a répondu « liste d'attente » ou « maintenance » (en-tête X-Cm-Access) : on relit l'état. Pendant une
  // relecture, le signal est seulement noté : un refus de /config qui porte l'en-tête la relancerait sans fin ; elle
  // en tient compte à sa fin (replayAccess).
  useEffect(() => {
    let timer: number | undefined
    const on = (e: Event) => {
      if (refreshing.current > 0) {
        const access = (e as CustomEvent<unknown>).detail
        if (typeof access === 'string') missedAccess.current = access
        return
      }
      window.clearTimeout(timer)
      timer = window.setTimeout(() => { refresh() }, 150)
    }
    window.addEventListener('cm-access', on)
    return () => { window.removeEventListener('cm-access', on); window.clearTimeout(timer) }
  }, [refresh])

  const blocked = launch?.access === 'waitlist' || launch?.access === 'maintenance' || launch?.access === 'provisional'
  const readGroups = useCallback(() => Promise.all([
    getGroups(ALL), getAccounts(ALL).catch(() => null), getCapabilities().catch(() => null),
    getInvitations().catch(() => []),
  ]).then(([g, got, cp, inv]) => {
    setGroups(g)
    // Liste illisible (réseau) : on ne conclut pas « aucun compte » (les pages afficheraient « Connecter un compte »).
    const a = got ?? [] as Account[]
    setAccounts(a)
    setAccountsReady(got != null)
    setCaps(cp)
    setInvitationList(inv)
    setSelState(cur => {
      const next = {
        groups: cur.groups.filter(id => g.some(x => x.id === id)),
        account: cur.account && a.some(x => `${x.platform}:${x.id}` === cur.account) ? cur.account : null,
      }
      if (next.groups.length !== cur.groups.length || next.account !== cur.account) writeSel(next)
      return next
    })
  }).catch(() => { setGroups([]) }), [])
  const reloadGroups = useCallback(async () => {
    if (!me || blocked || identity?.blocked_until) { setGroups([]); setAccountsReady(false); return }
    await readGroups()
  }, [me, blocked, identity?.blocked_until, readGroups])

  // Session perdue (401 sur un appel, voir api.ts) : une seule fois, on oublie la session ; les routes renvoient
  // alors vers /connexion?suite=<la page>, qui y ramène après la connexion.
  const meRef = useRef(me)
  useClientLayoutEffect(() => { meRef.current = me })
  useEffect(() => {
    onSessionLost(() => {
      if (!sessionExpired(!!meRef.current, leaving.current)) return
      meRef.current = null
      try { sessionStorage.setItem(EXPIRED_KEY, '1') } catch { /* stockage indisponible */ }
      cache.clear()
      setMe(null)
      setMeFailed(false)
      setConfig(null)
      setConfigFailed(false)
      setSpaces([])
    })
    return () => onSessionLost(null)
  }, [])

  useEffect(() => {
    forgetOldHome()
    refresh()
    getLaunchStatus().then(st => setLaunchStatus(cur => cur ?? st)).catch(() => {})
    publicConfig().then(c => {
      setGoogle(c.google_client_id)
      setAppleWebClientId(readAppleWebClientId(c))
      setAppUrl(c.app_url)
    }).catch(() => {})
  }, [refresh])
  const groupsInputsChanged = useChanged(me, blocked, identity?.blocked_until, spaces)
  if (groupsInputsChanged && (!me || blocked || identity?.blocked_until)) { setGroups([]); setAccountsReady(false) }
  useEffect(() => { if (me && !blocked && !identity?.blocked_until) readGroups() }, [me, blocked, identity?.blocked_until, readGroups, spaces])

  const byKey = useMemo(() => new Map(accounts.map(a => [`${a.platform}:${a.id}`, a])), [accounts])
  const orgOf = useCallback((platform: string, id: number) => byKey.get(`${platform}:${id}`)?.org_id ?? null, [byKey])
  const roleOf = useCallback((platform: string, id: number): CmRole => byKey.get(`${platform}:${id}`)?.role || 'admin', [byKey])
  const ownerOf = useCallback((x: { org_id?: number | null; owner_name?: string | null }) => {
    if (x.org_id == null) return null
    if (x.owner_name) return x.owner_name                 // groupe : nom de sa propriétaire, donné par le serveur
    const sp = spaces.find(s => s.org_id === x.org_id)
    if (sp) return ownerName(sp)
    // Tiroir pas (encore) dans /spaces : le nom du propriétaire porté par un de ses comptes.
    return accounts.find(a => a.org_id === x.org_id && a.mine === false)?.owner || null
  }, [spaces, accounts])

  const account = sel.account
  const pickedGroups = groups.filter(g => sel.groups.includes(g.id))
  const group = !account && pickedGroups.length === 1 ? groups.find(g => sel.groups.includes(g.id)) ?? null : null
  // Tiroir où agir : celui du compte ou du groupe choisi, sinon le mien.
  const org = useMemo(() => {
    const picked = account ? byKey.get(account) : undefined
    if (picked) return picked.org_id ?? null
    if (group) return group.org_id ?? null
    return null
  }, [account, byKey, group])
  const setGroup = (id: number | null) => setSel({ groups: id == null ? [] : [id], account: null })
  const toggleGroup = (id: number) => setSel({ groups: sel.groups.includes(id) ? sel.groups.filter(x => x !== id) : [...sel.groups, id], account: null })
  const setAccount = (key: string | null) => setSel({ groups: key ? [] : sel.groups, account: key })
  // Ce navigateur cesse de recevoir les notifications (abonnement retiré avant de couper la session). Google ne
  // reconnecte plus tout seul ce navigateur (connexion automatique) : sinon « Se déconnecter » ne tiendrait pas.
  const signOut = async () => {
    leaving.current = true
    forgetGoogleAuto()
    try { await disablePush().catch(() => {}); await apiLogout() } finally { cache.clear(); setMe(null); setMeFailed(false); setLaunch(null); setConfig(null); setConfigFailed(false); setSpaces([]) }
  }
  // Partout : API plus ancienne ou erreur → au moins ce site (déconnexion simple), puis comme signOut.
  const signOutAll = async () => {
    leaving.current = true
    forgetGoogleAuto()
    try {
      await disablePush().catch(() => {})
      await apiLogoutAll().catch(() => apiLogout())
    } finally { cache.clear(); setMe(null); setMeFailed(false); setLaunch(null); setConfig(null); setConfigFailed(false); setSpaces([]) }
  }

  const expectSignOut = useCallback((on = true) => { leaving.current = on }, [])

  const pickedKey = pickedGroups.map(g => g.id).join(',')
  const scope = useMemo<Scope>(() => {
    if (account) {
      const a = byKey.get(account)
      const [p, id] = account.split(':')
      return a ? { org: null, group: null, scope: `acc:${p}:${id}` } : ALL
    }
    if (pickedGroups.length) return { org: null, group: null, scope: pickedGroups.map(g => `group:${g.id}`).join(',') }
    return ALL
  }, [account, byKey, pickedKey]) // eslint-disable-line react-hooks/exhaustive-deps -- pickedGroups comparé par ses id (tableau neuf à chaque rendu) : le périmètre garde son identité

  const value: SessionCtx = { me, ready, launch, launchStatus, reloadLaunch, googleClientId, appleWebClientId, appUrl, config,
    configError: configUnavailable(configFailed, config), sessionError: meFailed && !me, spaces, org, groups,
    picked: pickedGroups.map(g => g.id), group, setGroup, toggleGroup,
    account, setAccount, accounts, accountsReady, caps, orgOf, roleOf, ownerOf, invitations, invitationList,
    identity, setIdentity, reloadGroups, scope, refresh, signOut, signOutAll, expectSignOut }
  // Page pré-rendue en cours d'hydratation : la session lue arrive à la page en transition, après la reprise du HTML.
  // Une mise à jour ordinaire ferait redessiner les parties pas encore hydratées (erreur React 421).
  const deferred = useDeferredValue(value)
  const caughtUp = deferred.ready === ready && deferred.me === me
  useEffect(() => { if (ready && caughtUp) hydrating = false }, [ready, caughtUp])
  return <Ctx.Provider value={hydrating ? deferred : value}>{children}</Ctx.Provider>
}

let hydrating = false
/** Appelé juste avant hydrateRoot (main.tsx) : voir SessionProvider. */
export function sessionDuringHydration() { hydrating = true }

export function useSession(): SessionCtx {
  const c = useContext(Ctx)
  if (!c) throw new Error('SessionProvider manquant')
  return c
}

// Cache mémoire des lectures : une page revisitée s'affiche aussitôt avec ses dernières données,
// puis se met à jour en arrière-plan (« stale-while-revalidate »).
const cache = new Map<string, unknown>()

/** Charge une ressource liée au périmètre courant (espace + groupe) ; `reload()` la relit. */
export function useLoad<T>(fn: (scope: Scope) => Promise<T>, deps: unknown[] = []) {
  const { scope } = useSession()
  const key = `${fn.toString()}|${JSON.stringify(scope)}|${JSON.stringify(deps)}`
  const [data, setData] = useState<T | null>(() => (cache.get(key) as T) ?? null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  const keyChanged = useChanged(key, tick)
  if (keyChanged) {
    setLoading(true)
    if (cache.has(key)) setData(cache.get(key) as T)
  }
  useEffect(() => {
    let alive = true
    fn(scope).then(d => { cache.set(key, d); if (alive) { setData(d); setError(null) } })
      .catch(e => { if (alive) setError(e?.message || t('Erreur')) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [key, tick]) // eslint-disable-line react-hooks/exhaustive-deps -- key contient déjà le texte de fn, scope et deps ; fn est une fonction neuve à chaque rendu
  return { data, error, loading, reload: () => setTick(n => n + 1), setData }
}

/** Vide le cache (déconnexion). */
export const clearCache = () => cache.clear()

/** Ce que je peux faire. `canEdit` : publier sur au moins un compte affiché (ou le compte choisi) ;
 *  `canAdmin` : gérer le tiroir où j'agis (le mien : toujours ; celui d'une autre personne : jamais, le serveur
 *  plafonne mon rôle à « Peut publier »). */
export function useRole() {
  const { spaces, org, caps, account, roleOf } = useSession()
  const role = spaces.find(s => s.org_id === org)?.cm_role || 'admin'
  let canEdit = role !== 'viewer'
  if (account) { const [p, id] = account.split(':'); canEdit = roleOf(p, Number(id)) !== 'viewer' }
  else if (caps) canEdit = caps.can_publish_any
  return { role, canEdit, canAdmin: role === 'admin' }
}
