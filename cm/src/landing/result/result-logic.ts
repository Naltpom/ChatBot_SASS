// Ce que l'accueil /accueil/result annonce de chaque réseau, tiré de son état du jour (plateformes-logic) : le titre ne
// cite que les réseaux où la vidéo part vraiment à l'heure, et le reste est dit juste en dessous.
// Textes : clés françaises à passer à t().
import { platformDef } from '../../core/platforms.ts'
import { BETA_STEPS, type Step } from '../etapes-logic.ts'
import { isOpen, type NetworkState } from '../plateformes-logic.ts'

/** `publie` : part à l'heure choisie ; `brouillon` : arrive en brouillon ou en privé, à terminer dans l'app du réseau. */
export type Reach = 'publie' | 'brouillon' | 'bientot'

export function reachOf(s: NetworkState): Reach {
  if (!isOpen(s)) return 'bientot'
  return platformDef(s.platform).inboxDrafts ? 'brouillon' : 'publie'
}

const RANK: Record<Reach, number> = { publie: 0, brouillon: 1, bientot: 2 }

/** Ce qui marche d'abord, puis le reste ; l'ordre du registre dans chaque groupe. */
export function byReach(states: readonly NetworkState[]): NetworkState[] {
  return [...states].sort((a, b) => RANK[reachOf(a)] - RANK[reachOf(b)])
}

/** Au-delà, le titre compte les réseaux au lieu de les nommer : il resterait lisible sur un téléphone. */
export const HERO_NAMES_MAX = 4

export type HeroNetworks = { kind: 'names'; names: string[] } | { kind: 'count'; n: number }

/** Réseaux cités par le titre. Le podcast reçoit le son de la vidéo : il est nommé « ton podcast », en dernier pour que
 *  le possessif ferme la liste. */
export function heroNetworks(states: readonly NetworkState[]): HeroNetworks {
  const live = states.filter(s => reachOf(s) === 'publie')
  if (live.length > HERO_NAMES_MAX) return { kind: 'count', n: live.length }
  const names = live.filter(s => s.platform !== 'podcast').map(s => s.name)
  return { kind: 'names', names: live.some(s => s.platform === 'podcast') ? [...names, 'ton podcast'] : names }
}

export interface PendingGroup { reach: Exclude<Reach, 'publie'>; badge: string; detail: string | null; networks: NetworkState[] }

/** Réseaux absents du titre, groupés par état (même pastille, même attente), dans l'ordre de `byReach`. */
export function pendingGroups(states: readonly NetworkState[]): PendingGroup[] {
  const groups: PendingGroup[] = []
  for (const s of byReach(states)) {
    const reach = reachOf(s)
    if (reach === 'publie') continue
    const g = groups.find(x => x.reach === reach && x.badge === s.badge && x.detail === s.detail)
    if (g) g.networks.push(s)
    else groups.push({ reach, badge: s.badge, detail: s.detail, networks: [s] })
  }
  return groups
}

/** Étapes de l'accueil, chacune avec ce qu'on obtient. La date de naissance est annoncée avec sa raison. */
export const RESULT_STEPS: readonly Step[] = [
  { title: 'Crée ton compte', text: 'Par e-mail, Google ou Apple, puis ton prénom, ton nom et ta date de naissance, qui sert seulement à vérifier l’âge minimum.' },
  { title: 'Relie tes comptes', text: 'Par la page de connexion officielle de chaque réseau. Chapote CM ne voit jamais tes mots de passe.' },
  { title: 'Envoie ta vidéo une fois', text: 'Choisis les comptes, une légende commune ou une par réseau, et l’heure.' },
  { title: 'Elle part à l’heure', text: 'Même ordinateur éteint. Le planning te montre ce qui est parti, programmé ou en échec, réseau par réseau.' },
]

/** Bêta privée : la liste d'attente remplace la création du compte. */
export function resultSteps(beta: boolean): Step[] {
  return beta ? [...BETA_STEPS, ...RESULT_STEPS.slice(1)] : [...RESULT_STEPS]
}
