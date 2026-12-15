// Accueil « / » : ce que la page dit des réseaux, tiré de la vue bêta de leur état (plateformes-logic, par demo-logic).
// Textes : clés françaises à passer à t().
import type { Platform } from '../../../../core/socle/platforms.ts'
import type { DemoNet } from '../demo-logic.ts'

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

/** Notifications du téléphone du premier écran, dans cet ordre : la corvée de chaque réseau qui reçoit la vidéo. */
export const NOTIFICATIONS: readonly Platform[] = ['youtube', 'podcast', 'instagram', 'tiktok']

/** Réseaux des notifications, parmi ceux qui reçoivent vraiment la vidéo. */
export function notifications(r: Repartition): DemoNet[] {
  const ouverts = [...r.direct, ...r.brouillon]
  return NOTIFICATIONS.flatMap(p => ouverts.filter(n => n.platform === p))
}

/** `repos` : pas encore jouée ; `joue` : la démo à l'écran ; `fin` : état final (déjà passée, ou mouvement réduit). */
export type EtatDemo = 'repos' | 'joue' | 'fin'

/** Jour court et heure sur 24 h dans la langue donnée : « jeu. 18:23 », « Thu 18:23 ». */
export function libelleProgramme(date: Date, langue: string): string {
  return new Intl.DateTimeFormat(langue, { weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date)
}
