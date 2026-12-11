import Svg, { Path } from 'react-native-svg'
import { SVG_HIDDEN } from './Icon'

/** Glyphe plein : un tracé de la case 24 × 24 rempli de `color`, formes imbriquées creusées (evenodd). Décoratif :
 *  le texte voisin le nomme. */
export function Glyph({ d, size = 32, color }: { d: string; size?: number; color: string }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" {...SVG_HIDDEN}>
      <Path d={d} fill={color} fillRule="evenodd" />
    </Svg>
  )
}
