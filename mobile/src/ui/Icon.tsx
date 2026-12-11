import { Platform } from 'react-native'
import Svg, { Path } from 'react-native-svg'
import { PATHS, type IconName } from './icons'
import { useTheme } from './theme'

export type { IconName }

/** Dessin masqué aux lecteurs d'écran. Sur le web, react-native-svg passe ses props au `<svg>` du DOM, qui ne connaît
 *  que `aria-hidden` ; sur Android et iOS, `Svg` n'en tient pas compte. */
export const SVG_HIDDEN = Platform.OS === 'web'
  ? { 'aria-hidden': true } as const
  : { accessibilityElementsHidden: true, importantForAccessibility: 'no-hide-descendants' } as const

export function Icon({ name, size = 20, color, strokeWidth = 1.9 }: { name: IconName; size?: number; color?: string; strokeWidth?: number }) {
  const { c } = useTheme()
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color || c.text} strokeWidth={strokeWidth}
         strokeLinecap="round" strokeLinejoin="round" {...SVG_HIDDEN}>
      <Path d={PATHS[name]} />
    </Svg>
  )
}
