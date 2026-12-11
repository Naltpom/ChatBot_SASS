// Textes composés de l'accueil /accueil/result, traduits par t() : listes de noms et titre des réseaux.
import { t } from '../../i18n'
import type { HeroNetworks } from './result-logic.ts'

export const joinNames = (names: readonly string[]): string =>
  names.length > 1 ? t('{first} et {last}', { first: names.slice(0, -1).join(', '), last: names.at(-1) }) : names[0] ?? ''

/** Libellé repris en milieu de phrase ; les noms propres qu'il contient (TikTok, Meta) gardent leur majuscule. */
export const lowerFirst = (s: string): string => s.charAt(0).toLowerCase() + s.slice(1)

/** Fin du titre : les réseaux où la vidéo part à l'heure. */
export function heroTarget(h: HeroNetworks): string {
  if (h.kind === 'count') return t('Ta vidéo part sur tes {n} réseaux.', { n: h.n })
  return t('Ta vidéo part sur {list}.', { list: joinNames(h.names.map(n => t(n))) })
}

export function finalTitle(h: HeroNetworks): string {
  if (h.kind === 'count') return t('Ta prochaine vidéo part à l’heure, sur tes {n} réseaux.', { n: h.n })
  return t('Ta prochaine vidéo part à l’heure sur {list}.', { list: joinNames(h.names.map(n => t(n))) })
}
