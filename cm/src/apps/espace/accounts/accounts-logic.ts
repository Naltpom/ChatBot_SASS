// Logique de la page Comptes : les règles communes avec l'app (états, tri, filtres, sections, sélection en lot,
// groupes) viennent du module partagé (src/core, copie de shared/cm-core) ; ici seulement ce qui est propre au site.
import type { Platform } from '../../../lib/api'
import { PLATFORM_ORDER } from '../../../core/socle/accounts.ts'
import { configEnabled, isOAuth, platformDef, type ConfigFlag } from '../../../core/socle/platforms.ts'
import { networkClosed, type NetworkConfig } from '../../../core/socle/networks.ts'

export * from '../../../core/socle/accounts.ts'

/** Connexion possible d'après /config (drapeau de la plateforme dans le registre commun). */
export function connectEnabled(config: Partial<Record<ConfigFlag, boolean>> | null | undefined, p: Platform): boolean {
  return configEnabled(config, p)
}
type ChoiceConfig = Partial<Record<ConfigFlag, boolean>> & NetworkConfig
/** Plateformes proposées par « Connecter un compte » de Mes réseaux : jamais un réseau fermé à la personne ; les
 *  optionnelles (`optIn` : Threads, Facebook, Podcast) seulement quand /config les ouvre (les autres sont toujours
 *  listées, grisées si le module est éteint). */
export function addChoices(config: ChoiceConfig | null | undefined): Platform[] {
  return PLATFORM_ORDER.filter(p => !networkClosed(config, p) && (platformDef(p).optIn ? connectEnabled(config, p) : true))
}
/** Plateformes connectées par la page de la plateforme (OAuth) : seules proposées là où un clic l'ouvre directement
 *  (accueil, fiche d'un groupe). Une émission de podcast naît d'un formulaire, seulement depuis Mes réseaux. */
export function connectChoices(config: ChoiceConfig | null | undefined): Platform[] {
  return addChoices(config).filter(isOAuth)
}
/** Le compte de cette plateforme naît d'un formulaire de Chapote (émission de podcast), pas d'une connexion chez elle. */
export const connectsByForm = (p: Platform): boolean => !isOAuth(p)
/** Droits d'un compte de la vue « Tous » (ManagedAccount), avec les replis d'un serveur qui ne les envoie pas. */
interface ReconnectRights { platform: Platform; role?: string; mine?: boolean; can_manage?: boolean; can_reconnect?: boolean }
/** Reconnecter : un réseau, par l'administrateur de l'espace du compte (`can_reconnect`) ; une émission de podcast,
 *  par son propriétaire seulement (sa route de reconnexion le demande). */
export function canReconnectAccount(a: ReconnectRights): boolean {
  const manage = a.can_manage ?? ((a.role || 'admin') === 'admin' && a.mine !== false)
  return isOAuth(a.platform) ? (a.can_reconnect ?? (manage || a.role === 'admin')) : manage
}
/** Pastilles de filtre par plateforme (planning, vidéos) : TikTok, YouTube, Instagram toujours ; les optionnelles
 *  (Threads, Facebook) seulement avec un compte de cette plateforme. */
export function chipPlatforms(accounts: { platform: Platform }[]): Platform[] {
  return PLATFORM_ORDER.filter(p => !platformDef(p).optIn || accounts.some(a => a.platform === p))
}
