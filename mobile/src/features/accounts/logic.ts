// Logique pure des comptes (testée avec Node, sans React Native). Les règles communes avec le site (états, tri,
// filtres, sections, sélection en lot, groupes) viennent du module partagé (src/core, copie de shared/cm-core) ;
// ici seulement ce qui est propre à l'app.
import type { Account, Config, Group, Platform } from '../../lib/api'
import { PLATFORM_ORDER } from '../../core/accounts.ts'

export * from '../../core/accounts.ts'

export const akey = (p: Platform, id: number) => `${p}:${id}`

export const CONNECT_HINT: Record<Platform, string> = {
  tiktok: 'Pour connecter un autre compte, connectez-vous d’abord à ce compte sur tiktok.com dans le navigateur du téléphone.',
  youtube: 'Pour une chaîne de marque, choisissez-la sur l’écran Google qui s’ouvre.',
  instagram: 'Compte professionnel (Créateur ou Entreprise) seulement.',
  threads: 'Le profil Threads connecté dans le navigateur du téléphone.',
  facebook: 'Vous choisissez ensuite les Pages à connecter (rôle qui permet de publier).',
}
/** Ce qu'est le compte quand le nom de la plateforme ne suffit pas : « Profil Threads », « Page Facebook » (+ catégorie). */
export function accountKind(a: { platform: Platform; category?: string | null }): string | null {
  if (a.platform === 'threads') return 'Profil Threads'
  if (a.platform === 'facebook') return 'Page Facebook'
  return null
}

export const BROWSER_HINT = 'Si cm.chapote.fr vous demande de vous connecter, connectez-vous puis relancez la connexion.'

export function connectEnabled(config: Pick<Config, 'tiktok' | 'youtube' | 'instagram_api' | 'threads' | 'facebook'> | null, p: Platform): boolean {
  return (p === 'tiktok' ? config?.tiktok : p === 'youtube' ? config?.youtube : p === 'instagram' ? config?.instagram_api
    : p === 'threads' ? config?.threads : config?.facebook) ?? false
}

/** Plateformes proposées à la connexion (inscription, fiche d'un groupe) : Threads et Pages Facebook seulement quand
 *  le serveur les ouvre ; les autres toujours (leur page dit si le module est indisponible). */
export const offeredPlatforms = (config: Parameters<typeof connectEnabled>[0]): Platform[] =>
  PLATFORM_ORDER.filter(p => (p !== 'threads' && p !== 'facebook') || connectEnabled(config, p))

export const groupsOf = <G extends Group>(groups: G[], a: Pick<Account, 'platform' | 'id'>) =>
  groups.filter(g => g.accounts.some(x => x.platform === a.platform && x.id === a.id))

const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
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

