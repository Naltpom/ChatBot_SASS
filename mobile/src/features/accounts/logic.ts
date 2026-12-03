// Logique pure des comptes (testée avec Node, sans React Native). Les règles communes avec le site (états, tri,
// filtres, sections, sélection en lot, groupes) viennent du module partagé (src/core, copie de shared/cm-core) ;
// ici seulement ce qui est propre à l'app.
import type { Account, Config, Group, Platform } from '../../lib/api'
import { PLATFORM_ORDER } from '../../core/accounts.ts'
import { fold } from '../../core/text.ts'
import { APP_PLATFORMS, configEnabled, PLATFORM_IDS, platformDef, type ConfigFlag } from '../../lib/platforms.ts'

export * from '../../core/accounts.ts'

export const akey = (p: Platform, id: number) => `${p}:${id}`

/** Astuce de connexion de chaque plateforme (clé i18n ; registre lib/platforms.ts, connectHint). */
export const CONNECT_HINT = Object.fromEntries(PLATFORM_IDS.map(p => [p, APP_PLATFORMS[p].connectHint])) as Record<Platform, string>
/** Ce qu'est le compte quand le nom de la plateforme ne suffit pas : « Profil Threads », « Page Facebook » (+ catégorie). */
export function accountKind(a: { platform: Platform; category?: string | null }): string | null {
  return APP_PLATFORMS[a.platform]?.kindLabel ?? null
}

export const BROWSER_HINT = 'Si cm.chapote.fr vous demande de vous connecter, connectez-vous puis relancez la connexion.'

export function connectEnabled(config: Pick<Config, ConfigFlag> | null, p: Platform): boolean {
  return configEnabled(config, p)
}

/** Plateformes proposées à la connexion (inscription, fiche d'un groupe) : Threads et Pages Facebook seulement quand
 *  le serveur les ouvre ; les autres toujours (leur page dit si le module est indisponible). */
export const offeredPlatforms = (config: Parameters<typeof connectEnabled>[0]): Platform[] =>
  PLATFORM_ORDER.filter(p => !platformDef(p).optIn || connectEnabled(config, p))

export const groupsOf = <G extends Group>(groups: G[], a: Pick<Account, 'platform' | 'id'>) =>
  groups.filter(g => g.accounts.some(x => x.platform === a.platform && x.id === a.id))

/** Filtre d'une liste déjà chargée (choix des comptes d'un groupe ou d'un accès). */
export function filterAccounts<A extends Pick<Account, 'name' | 'platform'> & { username?: string; handle?: string | null }>(list: A[], q: string): A[] {
  // @ gardé (at: false) : la recherche porte sur nom, pseudo, handle et plateforme mis bout à bout.
  const t = fold(q.trim(), { at: false })
  if (!t) return list
  return list.filter(a => fold(`${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.platform}`, { at: false }).includes(t))
}

/** Jeton de reprise quand le compte est déjà relié ailleurs (erreur `account_taken`). */
export function claimToken(e: unknown): string | null {
  const d = (e as { data?: Record<string, unknown> } | null)?.data
  return d && d.code === 'account_taken' && typeof d.claim_token === 'string' ? d.claim_token : null
}

