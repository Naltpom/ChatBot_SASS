// Section Bénéfice de /test-accueil : découpe d'un texte traduit autour de son nombre, pour le composer en grand.

/** Texte avant et après `{n}` dans `gabarit` (la traduction place le nombre où sa langue le veut). Sans `{n}` :
 *  tout le texte après. */
export function autourDuNombre(gabarit: string): [string, string] {
  const i = gabarit.indexOf('{n}')
  return i < 0 ? ['', gabarit] : [gabarit.slice(0, i), gabarit.slice(i + 3)]
}
