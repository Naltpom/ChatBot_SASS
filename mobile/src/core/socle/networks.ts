// FICHIER COPIÉ depuis shared/cm-core/socle/networks.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Réseaux ouverts à une personne, communs au site et à l'app : quels réseaux elle peut connecter, quels comptes peuvent
// publier, la liste unique de Mes réseaux (comptes et chaînes Twitch ensemble), le motif d'une publication mise en
// attente et le refus `platform_off` de l'API. Sans interface ; libellés en français, traduits par le t() de chaque
// projet.
import { problemOf, type AccountLike, type Filter } from './accounts.ts'
import { PLATFORM_IDS, isPlatform, platformDef, type Platform } from './platforms.ts'
import { twitchName, twitchNeedsReconnect, twitchRubric, type TwitchAccount, type TwitchAccounts } from './twitch.ts'

/** Réseau : une plateforme de publication du registre, ou Twitch (lu par Clip Maker, ne publie rien). */
export type Network = Platform | 'twitch'
/** Ordre affiché : celui du registre, Twitch en dernier. */
export const NETWORK_IDS: readonly Network[] = [...PLATFORM_IDS, 'twitch']
export const isNetwork = (x: unknown): x is Network => x === 'twitch' || isPlatform(x)
export const networkLabel = (n: Network): string => (n === 'twitch' ? 'Twitch' : platformDef(n).label)

/** Clé de la fonctionnalité qui ouvre un réseau à une personne. */
export const platformFeatureKey = (n: string): string => `platform_${n}`
export const isPlatformFeatureKey = (key: string): boolean => key.startsWith('platform_')

/** Fonctions de /config qui disent les réseaux ouverts à la personne : `platform_access` (un booléen par réseau), ou
 *  une clé `platform_<réseau>` par réseau. Absentes : serveur qui ne les annonce pas, chaque réseau suit alors son
 *  propre repli. */
export interface NetworkFeatures {
  platform_access?: Partial<Record<string, boolean>> | null
  platform_tiktok?: boolean; platform_youtube?: boolean; platform_instagram?: boolean; platform_threads?: boolean
  platform_facebook?: boolean; platform_podcast?: boolean; platform_linkedin?: boolean; platform_twitch?: boolean
}
export interface NetworkConfig { features?: NetworkFeatures | null; platform_access?: Partial<Record<string, boolean>> | null }

/** Réseau ouvert à la personne : vrai, faux, ou null quand /config ne le dit pas. */
export function networkAccess(config: NetworkConfig | null | undefined, n: Network): boolean | null {
  const f = config?.features
  const map = f?.platform_access ?? config?.platform_access
  const v = map?.[n] ?? (f as Record<string, unknown> | null | undefined)?.[platformFeatureKey(n)]
  return typeof v === 'boolean' ? v : null
}
/** Réseau fermé à la personne (jamais proposé à la connexion). */
export const networkClosed = (config: NetworkConfig | null | undefined, n: Network): boolean => networkAccess(config, n) === false

/** Choix Twitch de « Connecter un compte » : caché, proposé, ou grisé quand Twitch n'est pas configuré sur le serveur.
 *  Sans annonce de /config : proposé seulement si Clip Maker lit la liste des chaînes (`twitchRubric`). */
export type TwitchOffer = 'hidden' | 'open' | 'unavailable'
export function twitchOffer(config: NetworkConfig | null | undefined, data: Pick<TwitchAccounts, 'enabled'> | null, error: unknown): TwitchOffer {
  const access = networkAccess(config, 'twitch')
  if (access === false) return 'hidden'
  if (access === null) return twitchRubric(data, error) === 'ready' ? 'open' : 'hidden'
  if ((error as { status?: unknown } | null)?.status === 403) return 'hidden'
  return data && !data.enabled ? 'unavailable' : 'open'
}
/** Texte du choix Twitch. */
export const TWITCH_CONNECT_HINT = 'Votre chaîne Twitch, pour que Clip Maker lise vos clips et vos streams.'

// ---- Publication d'un compte (GET /api/cm/accounts → can_post, blocked_reason)

/** `can_post` faux : le compte reste listé avec ses statistiques, sans publication. `blocked_reason` : `platform_off`
 *  (réseau fermé pour la personne), `no_publishing` (réseau qui ne publie pas), ou un motif plus récent. Absents :
 *  serveur qui ne les envoie pas, le compte publie. */
export interface PostRight { can_post?: boolean; blocked_reason?: string | null }
export const canPost = (a: PostRight): boolean => a.can_post !== false

/** Mention sur la ligne d'un compte qui ne publie pas ; null s'il publie. */
export function postBlockedLabel(a: PostRight): string | null {
  if (canPost(a)) return null
  return a.blocked_reason === 'no_publishing' ? NO_PUBLISHING_LABEL : 'Publication fermée'
}
export const NO_PUBLISHING_LABEL = 'Ne publie pas (Clip Maker)'
/** Motif affiché là où l'on choisit les comptes d'une publication ; null s'il publie. */
export function postBlockedReason(a: PostRight): string | null {
  if (canPost(a)) return null
  return a.blocked_reason === 'no_publishing' ? NO_PUBLISHING_LABEL : 'Réseau fermé pour ce compte'
}

/** Comptes de publication d'une réponse de l'API : seulement les plateformes du registre (une chaîne Twitch n'y entre
 *  pas), et `can_publish` faux pour un compte qui ne peut pas publier, pour que chaque sélecteur l'écarte. */
export function publishableAccounts<A extends { platform: string; can_publish: boolean } & PostRight>(list: readonly A[]): A[] {
  return list.filter(a => isPlatform(a.platform)).map(a => (canPost(a) || !a.can_publish ? a : { ...a, can_publish: false }))
}

// ---- Chaînes Twitch : dans la liste des comptes (platform « twitch ») ou par GET /api/cm/twitch/accounts

/** Ce qu'une ligne « twitch » de la liste des comptes peut porter. */
export interface TwitchAccountRow {
  platform: string; id: number; name?: string | null; username?: string | null; handle?: string | null; login?: string | null
  display_name?: string | null; avatar_url?: string | null; profile_image_url?: string | null; needs_reconnect?: boolean
  status?: string | null; connected_at?: string | null; twitch_user_id?: string | null; broadcaster_type?: string | null
  can_reconnect?: boolean
}

/** Chaîne Twitch ; `can_reconnect` faux (liste des comptes) : réseau Twitch fermé pour la personne. */
export type TwitchChannel = TwitchAccount & { can_reconnect?: boolean }

/** Ligne de la liste des comptes lue comme une chaîne Twitch ; une connexion expirée se lit « à reconnecter ». */
export function twitchFromRow(a: TwitchAccountRow): TwitchChannel {
  const login = a.login || a.username || a.handle || a.display_name || a.name || ''
  const lost = !!a.needs_reconnect || ['expired', 'reconnect', 'update_permissions'].includes(a.status || '')
  return {
    id: a.id, twitch_user_id: a.twitch_user_id || '', login, display_name: a.display_name || a.name || login,
    profile_image_url: a.profile_image_url ?? a.avatar_url ?? null, broadcaster_type: a.broadcaster_type || '', scopes: [],
    status: lost ? 'reconnect' : 'ok', connected_at: a.connected_at ?? null, checked_at: null,
    ...(typeof a.can_reconnect === 'boolean' ? { can_reconnect: a.can_reconnect } : {}),
  }
}

/** « Reconnecter » proposé sur une chaîne : choix Twitch pas caché, et la ligne ne dit pas le réseau fermé. */
export const twitchCanReconnect = (offer: TwitchOffer, a: TwitchChannel): boolean => offer !== 'hidden' && a.can_reconnect !== false

/** Sépare une réponse de GET /api/cm/accounts : comptes des plateformes du registre (publiables ou non, voir
 *  publishableAccounts) et chaînes Twitch ; une autre plateforme inconnue est ignorée, une chaîne déconnectée aussi. */
export function splitNetworks<A extends { platform: string; can_publish: boolean } & PostRight>(list: readonly (A | TwitchAccountRow)[]):
  { accounts: A[]; twitch: TwitchChannel[] } {
  const twitch = list.filter(a => a.platform === 'twitch' && (a as TwitchAccountRow).status !== 'disconnected').map(a => twitchFromRow(a as TwitchAccountRow))
  return { accounts: publishableAccounts(list.filter((a): a is A => isPlatform(a.platform))), twitch }
}

/** Chaînes des deux sources, une fois chacune (par id) ; celles de GET /twitch/accounts d'abord, plus complètes, avec
 *  le `can_reconnect` que donne l'autre source. */
export function mergeTwitch(...lists: (readonly TwitchChannel[] | null | undefined)[]): TwitchChannel[] {
  const at = new Map<number, number>()
  const out: TwitchChannel[] = []
  for (const list of lists) for (const a of list || []) {
    const i = at.get(a.id)
    if (i === undefined) { at.set(a.id, out.length); out.push(a) }
    else if (out[i].can_reconnect === undefined && a.can_reconnect !== undefined) out[i] = { ...out[i], can_reconnect: a.can_reconnect }
  }
  return out
}

// ---- Liste unique de Mes réseaux

export type NetworkRow<A> = { key: string; network: Platform; account: A } | { key: string; network: 'twitch'; twitch: TwitchAccount }
export type NetworkFilter = Filter | 'twitch'

const fold = (s: string) => s.normalize('NFD').replaceAll(/[̀-ͯ]/g, '').toLowerCase().replace(/^@/, '')
const twitchSort = (list: readonly TwitchAccount[]) => [...list].sort((x, y) =>
  Number(twitchNeedsReconnect(y)) - Number(twitchNeedsReconnect(x)) || fold(twitchName(x)).localeCompare(fold(twitchName(y))) || x.id - y.id)

/** Comptes (déjà triés par sortAccounts) et chaînes Twitch en une liste : ce qui demande une action d'abord, puis
 *  dans l'ordre des réseaux, Twitch en dernier. */
export function networkRows<A extends AccountLike>(accounts: readonly A[], twitch: readonly TwitchAccount[]): NetworkRow<A>[] {
  const row = (a: A): NetworkRow<A> => ({ key: `${a.platform}:${a.id}`, network: a.platform, account: a })
  const trow = (c: TwitchAccount): NetworkRow<A> => ({ key: `twitch:${c.id}`, network: 'twitch', twitch: c })
  const sorted = twitchSort(twitch)
  return [
    ...accounts.filter(a => problemOf(a)).map(row), ...sorted.filter(twitchNeedsReconnect).map(trow),
    ...accounts.filter(a => !problemOf(a)).map(row), ...sorted.filter(c => !twitchNeedsReconnect(c)).map(trow),
  ]
}

const rowTodo = <A extends AccountLike>(r: NetworkRow<A>) => ('account' in r ? problemOf(r.account) !== null : twitchNeedsReconnect(r.twitch))
const rowText = <A extends AccountLike>(r: NetworkRow<A>) => ('account' in r
  ? `${r.account.name || ''} ${r.account.username || ''} ${r.account.handle || ''}`
  : `${r.twitch.display_name} ${r.twitch.login}`)

/** Filtre (pastille) et recherche (nom, identifiant, sans accents ni @) sur la liste unique. */
export function filterNetworkRows<A extends AccountLike>(rows: readonly NetworkRow<A>[], filter: NetworkFilter, q: string): NetworkRow<A>[] {
  const needle = fold(q.trim())
  return rows.filter(r => (filter === 'all' || (filter === 'todo' ? rowTodo(r) : r.network === filter))
    && (!needle || fold(rowText(r)).includes(needle)))
}

export interface NetworkChip { value: NetworkFilter; count: number; alert: boolean }
/** Pastilles : Tous · À traiter (s'il y en a) · une par réseau présent (s'il y en a au moins deux). */
export function networkChips<A extends AccountLike>(rows: readonly NetworkRow<A>[]): NetworkChip[] {
  const todo = rows.filter(rowTodo).length
  const chips: NetworkChip[] = [{ value: 'all', count: rows.length, alert: false }]
  if (todo) chips.push({ value: 'todo', count: todo, alert: true })
  const present = NETWORK_IDS.filter(n => rows.some(r => r.network === n))
  if (present.length > 1) {
    for (const n of present) {
      const mine = rows.filter(r => r.network === n)
      chips.push({ value: n, count: mine.length, alert: mine.some(rowTodo) })
    }
  }
  return chips
}

// ---- Publication mise en attente (cible annulée par cm, reprise si la cause disparaît avant son heure)

const PAUSED: Record<string, { future: string; past: string }> = {
  platform_off: {
    future: 'Réseau fermé pour ce compte : la publication reprendra s’il est rouvert avant son heure.',
    past: 'Réseau fermé pour ce compte : la publication n’est pas partie.',
  },
  account_disconnected: {
    future: 'Compte déconnecté : la publication reprendra s’il est reconnecté avant son heure.',
    past: 'Compte déconnecté : la publication n’est pas partie.',
  },
}

export const PAUSE_EXPIRED_TEXT = 'L’heure est passée pendant la pause : reprogrammez cette publication.'

/** Motif d'une cible annulée par cm (réseau fermé, compte déconnecté), ou remise en brouillon parce que son heure est
 *  passée pendant une pause ; null pour une annulation par la personne ou un motif inconnu. `now` en millisecondes. */
export function pausedReason(t: { status: string; fail_reason?: string | null; scheduled_at: string }, now: number): string | null {
  if (t.status === 'DRAFT' && t.fail_reason === 'pause_expired') return PAUSE_EXPIRED_TEXT
  const p = t.status === 'CANCELLED' && t.fail_reason ? PAUSED[t.fail_reason] : undefined
  if (!p) return null
  return Date.parse(t.scheduled_at) > now ? p.future : p.past
}

// ---- En pause faute de droit (status PAUSED, motif platform_off ou kind_off)

/** État d'une cible que cm n'envoie pas tant que le propriétaire du compte n'a pas retrouvé le réseau ou la nature. */
export const PAUSED_STATUS = 'PAUSED'
export const PAUSED_LABEL = 'En pause : droits'
/** En-tête par lequel l'app annonce qu'elle sait afficher l'état PAUSED (sans lui : reçu comme CANCELLED). */
export const STATUSES_HEADER = 'X-Chapote-Statuses'
export const STATUSES_HEADER_VALUE = PAUSED_STATUS

/** Nature au pluriel, avec son article, dans « Votre compte ne peut plus publier {nature} sur {network}. ». */
export const KIND_PLURAL: Record<string, string> = {
  video: 'de vidéos', image: 'd’images', text: 'de textes', carousel: 'de carrousels', story: 'de stories',
  audio: 'd’épisodes', poll: 'de sondages', long_text: 'de textes longs', thread: 'de fils',
}

/** Message d'une cible en pause faute de droit : texte, réseau et nature (à traduire aussi) pour t() ; null sinon. */
export function pausedRights(t: { status: string; fail_reason?: string | null; platform: string }, kind?: string | null):
  { text: string; network: string; nature: string | null } | null {
  if (t.status !== PAUSED_STATUS) return null
  const network = isNetwork(t.platform) ? networkLabel(t.platform) : t.platform
  const nature = t.fail_reason === 'kind_off' ? KIND_PLURAL[kind || 'video'] ?? null : null
  return nature
    ? { text: 'Votre compte ne peut plus publier {nature} sur {network}.', network, nature }
    : { text: 'Votre compte ne peut plus publier sur {network}.', network, nature: null }
}

// ---- Refus de l'API : 403 { code: 'platform_off', platform }

/** Réseau refusé par l'API (`platform_off`) : son identifiant, `unknown` s'il n'est pas lisible ; null pour toute
 *  autre erreur. */
export function platformOffOf(e: unknown): Network | 'unknown' | null {
  if (!e || typeof e !== 'object' || (e as { status?: unknown }).status !== 403) return null
  const data = (e as { data?: unknown }).data
  if (!data || typeof data !== 'object' || (data as { code?: unknown }).code !== 'platform_off') return null
  const p = (data as { platform?: unknown }).platform
  return isNetwork(p) ? p : 'unknown'
}

/** Message d'un refus `platform_off` (texte et valeurs pour t()) ; null pour toute autre erreur. */
export function platformOffMessage(e: unknown): [string, Record<string, string>] | null {
  const n = platformOffOf(e)
  if (!n) return null
  return n === 'unknown'
    ? ['Ce réseau n’est pas ouvert pour votre compte.', {}]
    : ['{network} n’est pas ouvert pour votre compte.', { network: networkLabel(n) }]
}
