// Logique pure des comptes (testée avec Node, sans React Native). Les règles communes avec le site (états, tri,
// filtres, sections, sélection en lot, groupes) viennent du module partagé (src/core, copie de shared/cm-core) ;
// ici seulement ce qui est propre à l'app.
import type { Account, Config, Group, Platform } from '../../../lib/api'
import { PLATFORM_ORDER } from '../../../core/socle/accounts.ts'
import { APP_PLATFORMS, configEnabled, isOAuth, PLATFORM_IDS, platformDef, type ConfigFlag } from '../../../lib/platforms.ts'
import { networkClosed } from '../../../core/socle/networks.ts'

export * from '../../../core/socle/accounts.ts'

export const akey = (p: Platform, id: number) => `${p}:${id}`

/** Astuce de connexion de chaque plateforme (clé i18n ; registre lib/platforms.ts, connectHint). */
export const CONNECT_HINT = Object.fromEntries(PLATFORM_IDS.map(p => [p, APP_PLATFORMS[p].connectHint])) as Record<Platform, string>
/** Ce qu'est le compte quand le nom de la plateforme ne suffit pas : « Profil Threads », « Page Facebook » (+ catégorie). */
export function accountKind(a: { platform: Platform; category?: string | null }): string | null {
  return APP_PLATFORMS[a.platform]?.kindLabel ?? null
}

/** Droits d'un compte de la vue « Tous » (ManagedAccount), avec les replis d'un serveur qui ne les envoie pas. */
interface ReconnectRights { platform: Platform; role?: string; mine?: boolean; can_manage?: boolean; can_reconnect?: boolean }
/** Reconnecter : un réseau, par l'administrateur de l'espace du compte (`can_reconnect`) ; une émission de podcast,
 *  par son propriétaire seulement (sa route de reconnexion le demande). */
export function canReconnectAccount(a: ReconnectRights): boolean {
  const manage = a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
  return isOAuth(a.platform) ? (a.can_reconnect ?? (manage || a.role === 'admin')) : manage
}

export const BROWSER_HINT = 'Si cm.chapote.fr vous demande de vous connecter, connectez-vous puis relancez la connexion.'

export function connectEnabled(config: Pick<Config, ConfigFlag> | null, p: Platform): boolean {
  return configEnabled(config, p)
}
type ChoiceConfig = (Pick<Config, ConfigFlag> & Partial<Pick<Config, 'features'>>) | null

/** Plateformes proposées à la connexion par leur page d'autorisation (inscription, fiche d'un groupe) : jamais un
 *  réseau fermé à la personne ; Threads et Pages Facebook seulement quand le serveur les ouvre, les autres toujours
 *  (leur page dit si le module est indisponible). Une plateforme sans OAuth (émission de podcast) n'y est jamais :
 *  elle naît d'un formulaire de Mes réseaux, dans mon tiroir. */
export const offeredPlatforms = (config: ChoiceConfig): Platform[] =>
  PLATFORM_ORDER.filter(p => isOAuth(p) && !networkClosed(config, p) && (!platformDef(p).optIn || connectEnabled(config, p)))

/** Choix de « Connecter un compte » dans Mes réseaux, dans l'ordre du registre, sans les réseaux fermés à la
 *  personne ni les plateformes optionnelles (`optIn`) que le serveur n'ouvre pas, comme sur le site : page
 *  d'autorisation de la plateforme (`oauth`) ou formulaire propre (`form` : émission de podcast) ; `enabled` faux si
 *  le serveur n'ouvre pas une plateforme toujours listée. */
export interface ConnectChoice { platform: Platform; mode: 'oauth' | 'form'; enabled: boolean }
export const connectChoices = (config: ChoiceConfig): ConnectChoice[] =>
  PLATFORM_ORDER.filter(p => !networkClosed(config, p) && (!platformDef(p).optIn || connectEnabled(config, p)))
    .map(p => ({ platform: p, mode: isOAuth(p) ? 'oauth' : 'form', enabled: connectEnabled(config, p) }))

export const groupsOf = <G extends Group>(groups: G[], a: Pick<Account, 'platform' | 'id'>) =>
  groups.filter(g => g.accounts.some(x => x.platform === a.platform && x.id === a.id))

const fold = (s: string) => s.normalize('NFD').replaceAll(/[̀-ͯ]/g, '').toLowerCase()
/** Filtre d'une liste déjà chargée (choix des comptes d'un groupe ou d'un accès). */
export function filterAccounts<A extends Pick<Account, 'name' | 'platform'> & { username?: string; handle?: string | null }>(list: A[], q: string): A[] {
  const t = fold(q.trim())
  if (!t) return list
  return list.filter(a => fold(`${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.platform}`).includes(t))
}

/** Jeton de reprise quand le compte est déjà relié ailleurs (erreur `account_taken`). */
export function claimToken(e: unknown): string | null {
  const d = (e as { data?: Record<string, unknown> } | null)?.data
  return d && d.code === 'account_taken' && typeof d.claim_token === 'string' ? d.claim_token : null
}

export const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim())

