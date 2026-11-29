// « Icône assortie à la couleur » : l'interrupteur est une préférence enregistrée sur ce téléphone, sinon il
// suivrait l'icône du moment (éteint puis couleur orange = rallumé tout seul, et l'app reproposait l'icône).
// Jamais enregistré : on part de l'état réel (icône déjà assortie ou non).
export type IconFollow = 'on' | 'off' | null

export const followsColor = (stored: IconFollow, iconMatchesColor: boolean): boolean =>
  stored === 'on' ? true : stored === 'off' ? false : iconMatchesColor

/** Faut-il proposer l'icône de la nouvelle couleur ? Seulement si l'interrupteur est allumé. */
export const shouldOfferIcon = (follow: boolean, available: boolean): boolean => follow && available
