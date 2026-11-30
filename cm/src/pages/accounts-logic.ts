// Logique de la page Comptes : les règles communes avec l'app (états, tri, filtres, sections, sélection en lot,
// groupes) viennent du module partagé (src/core, copie de shared/cm-core) ; ici seulement ce qui est propre au site.
import type { Platform } from '../api'
import { PLATFORM_ORDER } from '../core/accounts.ts'

export * from '../core/accounts.ts'

/** Connexion possible d'après /config. */
export function connectEnabled(config: { tiktok?: boolean; youtube?: boolean; instagram_api?: boolean; threads?: boolean; facebook?: boolean } | null | undefined, p: Platform): boolean {
  if (!config) return false
  return (p === 'instagram' ? config.instagram_api : config[p]) ?? false
}
/** Plateformes proposées à la connexion : Threads et Facebook seulement quand /config les ouvre (les autres sont
 *  toujours listées, grisées si le module est éteint). */
export function connectChoices(config: Parameters<typeof connectEnabled>[0]): Platform[] {
  return PLATFORM_ORDER.filter(p => (p === 'threads' || p === 'facebook' ? connectEnabled(config, p) : true))
}
/** Pastilles de filtre par plateforme (planning, vidéos) : TikTok, YouTube, Instagram toujours ; Threads et Facebook
 *  seulement avec un compte de cette plateforme. */
export function chipPlatforms(accounts: { platform: Platform }[]): Platform[] {
  return PLATFORM_ORDER.filter(p => (p !== 'threads' && p !== 'facebook') || accounts.some(a => a.platform === p))
}
