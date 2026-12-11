// Page /test-accueil/result : ce que la page dit des réseaux, tiré de leur état du jour (demo-logic), et les
// questions fréquentes qu'elle reprend de l'accueil. Textes : clés françaises à passer à t().
import type { DemoNet } from '../demo-logic.ts'

export interface Repartition {
  /** Publiés à l'heure par Chapote CM. */
  direct: DemoNet[]
  /** Envoyés en brouillon, à terminer dans l'app du réseau. */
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
    ? 'Pose-la une fois sur ton planning. Elle part à l’heure sur {direct}. Dans {brouillon}, elle arrive en brouillon.'
    : 'Pose-la une fois sur ton planning. Elle part à l’heure sur {direct}.'
}

/** Le podcast en dernier : la phrase le nomme « ton podcast », pas comme un réseau. */
export function podcastEnDernier(nets: readonly DemoNet[]): DemoNet[] {
  return [...nets.filter(n => n.platform !== 'podcast'), ...nets.filter(n => n.platform === 'podcast')]
}

/** Questions de l'accueil (landing/faq.ts) reprises ici, dans l'ordre des objections d'un visiteur : prix, réseaux,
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
