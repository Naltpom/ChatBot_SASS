// Menu d'actions des cartes du planning, côté site : ce qui n'est pas déjà dans la logique commune
// (src/core/planning-actions.ts, copie de shared/cm-core : branchement des étapes sur l'API (execWith), droits
// (rightsOf), « autre chose qu'Ouvrir » (hasMoreThanOpen), marque de nature (kindBadge)). Pur, testé sous Node
// (planning-menu.test.ts) :
//   - menuItemsOf : éléments du menu (libellé traduit, plateformes concernées, icône, rouge pour Retirer) ;
//   - cardKey : identité d'une carte affichée.
import { listNames, namesOf, type PlanningAction, type PlanningActionId, type Translate } from '../core/planning-actions.ts'

type MenuIcon = 'external' | 'bolt' | 'check' | 'clock' | 'trash'
const ICON: Record<PlanningActionId, MenuIcon> = {
  open: 'external', publishNow: 'bolt', markPublished: 'check', hold: 'clock', remove: 'trash',
}
export interface PlanningMenuItem { id: PlanningActionId; label: string; detail?: string; icon: MenuIcon; danger: boolean }

/** Éléments du menu, dans l'ordre des actions ; sous-ligne : les plateformes concernées (sauf « Ouvrir »). */
export function menuItemsOf(actions: readonly PlanningAction[], t: Translate): PlanningMenuItem[] {
  return actions.map(a => ({
    id: a.id, label: t(a.label), icon: ICON[a.id], danger: a.danger,
    detail: a.id === 'open' ? undefined : listNames(namesOf(a.targets), t) || undefined,
  }))
}

/** Identité d'une carte affichée : la clé de groupe (« p123 ») se répète d'un jour à l'autre (vue Semaine : une carte
 *  par jour pour une publication sur plusieurs jours) ; l'heure de la carte les distingue. */
export const cardKey = (g: { key: string; at: string }) => `${g.key}@${g.at}`

/** Textes propres au menu du site (t() littéraux dans PlanningParts / PlanningMenu) : vérifiés par le test. */
export const PLANNING_MENU_UI_TEXTS: readonly string[] = [
  'Actions sur « {title} »', 'Plus d’actions', 'Un instant…', 'Cette action n’est plus possible : la publication a changé.',
  'Télécharger l’image', 'Copiez le texte, publiez vous-même dans {name}, puis revenez ici.', 'Lien de la publication {name}',
  'Voir l’image en grand', 'Image', 'Fermer', 'Erreur',
]
