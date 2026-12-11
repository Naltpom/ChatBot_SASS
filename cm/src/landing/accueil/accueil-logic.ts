// Accueil « / » : ce que la page dit des réseaux, tiré de la vue bêta de leur état (plateformes-logic, par demo-logic),
// et les questions fréquentes qu'elle reprend de landing/faq.ts. Textes : clés françaises à passer à t().
import type { Platform } from '../../core/platforms.ts'
import type { DemoNet } from '../demo-logic.ts'
import { FAQ } from '../faq.ts'

export interface Repartition {
  /** Publiés à l'heure par Chapote CM. */
  direct: DemoNet[]
  /** Arrivent dans l'app du réseau, où la personne valide la publication. */
  brouillon: DemoNet[]
  /** Fermés aux clients pour l'instant. */
  bientot: DemoNet[]
}

export function repartition(nets: readonly DemoNet[]): Repartition {
  return {
    direct: nets.filter(n => !n.off && n.done === 'ok'),
    brouillon: nets.filter(n => !n.off && n.done === 'inbox'),
    bientot: nets.filter(n => n.off),
  }
}

/** Phrase du premier écran : elle ne nomme que des réseaux qui reçoivent vraiment la vidéo. `{direct}` et
 *  `{brouillon}` : listes de noms. */
export function phraseReseaux(r: Repartition): string {
  return r.brouillon.length
    ? 'Pose-le une fois sur ton planning. Il part à l’heure sur {direct}. Dans {brouillon}, tu n’as plus qu’à valider la publication.'
    : 'Pose-le une fois sur ton planning. Il part à l’heure sur {direct}.'
}

/** Le podcast en dernier : la phrase le nomme « ton podcast », pas comme un réseau. */
export function podcastEnDernier(nets: readonly DemoNet[]): DemoNet[] {
  return [...nets.filter(n => n.platform !== 'podcast'), ...nets.filter(n => n.platform === 'podcast')]
}

/** Notifications du téléphone du premier écran, dans cet ordre : la corvée de chaque réseau qui reçoit la vidéo. */
export const NOTIFICATIONS: readonly Platform[] = ['youtube', 'podcast', 'instagram', 'tiktok']

/** Réseaux des notifications, parmi ceux qui reçoivent vraiment la vidéo. */
export function notifications(r: Repartition): DemoNet[] {
  const ouverts = [...r.direct, ...r.brouillon]
  return NOTIFICATIONS.flatMap(p => ouverts.filter(n => n.platform === p))
}

/** Questions de landing/faq.ts reprises ici, dans l'ordre des objections d'un visiteur : prix, réseaux,
 *  accès aux comptes, fichiers, compte, équipe. */
export const QUESTIONS = [
  'Combien ça coûte ?',
  'Quels réseaux puis-je utiliser aujourd’hui ?',
  'Mes comptes sont-ils en sécurité ?',
  'Où sont stockés mes fichiers ?',
  'Faut-il créer un nouveau compte ?',
  'Puis-je travailler en équipe ?',
] as const

export function questionsChoisies<Q extends readonly [string, string]>(faq: readonly Q[]): Q[] {
  return QUESTIONS.flatMap(q => faq.filter(([question]) => question === q))
}

/** Questions affichées par l'accueil, aussi déclarées aux moteurs (FAQPage du pré-rendu) et lues par l'assistant. */
export const FAQ_ACCUEIL = questionsChoisies(FAQ)
