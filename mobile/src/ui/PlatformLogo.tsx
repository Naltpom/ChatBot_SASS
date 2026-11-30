// Logos des plateformes (mêmes dessins que le site).
import Svg, { Circle, Defs, Path, RadialGradient, Rect, Stop } from 'react-native-svg'
import type { Platform } from '../lib/api'

export function PlatformLogo({ platform, size = 16 }: { platform: Platform; size?: number }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24' }
  if (platform === 'youtube') {
    return (
      <Svg {...common}>
        <Rect x="1" y="4.5" width="22" height="15" rx="4.5" fill="#FF0033" />
        <Path d="M10 8.6v6.8l5.8-3.4z" fill="#fff" />
      </Svg>
    )
  }
  if (platform === 'instagram') {
    return (
      <Svg {...common}>
        <Defs>
          <RadialGradient id="ig" cx="30%" cy="107%" r="150%">
            <Stop offset="0" stopColor="#FFD776" /><Stop offset=".1" stopColor="#FFD776" />
            <Stop offset=".5" stopColor="#F3425F" /><Stop offset="1" stopColor="#9F31E3" />
          </RadialGradient>
        </Defs>
        <Rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="url(#ig)" />
        <Rect x="6" y="6" width="12" height="12" rx="3.6" fill="none" stroke="#fff" strokeWidth="1.8" />
        <Circle cx="12" cy="12" r="2.9" fill="none" stroke="#fff" strokeWidth="1.8" />
        <Circle cx="15.9" cy="8.1" r="1" fill="#fff" />
      </Svg>
    )
  }
  if (platform === 'threads') {
    return (
      <Svg {...common}>
        <Rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#000" />
        <Path d="M15.6 11.4c-.1 0-.2-.1-.3-.1-.2-2.6-1.6-4.1-4-4.1-1.4 0-2.6.6-3.3 1.7l1.3.9c.5-.8 1.3-1 2-1 .8 0 1.5.3 1.9.8.3.4.5.9.6 1.5-.7-.1-1.4-.2-2.2-.1-2.2.1-3.6 1.4-3.5 3.2.1.9.5 1.7 1.3 2.2.7.4 1.5.6 2.4.6 1.2-.1 2.1-.5 2.8-1.3.5-.6.8-1.4.9-2.4.6.3 1 .8 1.2 1.3.4.9.4 2.4-.8 3.6-1.1 1.1-2.4 1.5-4.4 1.6-2.2 0-3.8-.7-4.9-2.1-1-1.3-1.5-3.1-1.5-5.4s.5-4.1 1.5-5.4c1.1-1.4 2.8-2.1 4.9-2.1 2.2 0 3.9.7 5 2.1.6.7 1 1.5 1.2 2.5l1.6-.4c-.3-1.2-.8-2.2-1.5-3.1-1.4-1.8-3.5-2.7-6.2-2.7-2.7 0-4.8.9-6.2 2.7C4.6 7.3 4 9.4 4 12s.6 4.7 1.9 6.3c1.4 1.8 3.5 2.7 6.2 2.7 2.4 0 4.1-.6 5.5-2 1.8-1.8 1.8-4.1 1.2-5.5-.4-1-1.3-1.8-2.4-2.3zm-4 3.9c-1 .1-2-.4-2-1.3 0-.7.5-1.4 2-1.5h.5c.6 0 1.1.1 1.6.2-.2 2.2-1.2 2.6-2.1 2.6z" fill="#fff" />
      </Svg>
    )
  }
  if (platform === 'facebook') {
    return (
      <Svg {...common}>
        <Circle cx="12" cy="12" r="10.5" fill="#0866FF" />
        <Path d="M13.4 22.4v-7.1h2.4l.4-2.8h-2.8v-1.8c0-.8.3-1.4 1.4-1.4h1.5V6.8c-.3 0-1.2-.1-2.2-.1-2.2 0-3.6 1.3-3.6 3.7v2.1H8.1v2.8h2.4v7.1" fill="#fff" />
      </Svg>
    )
  }
  const d = 'M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z'
  return (
    <Svg {...common}>
      <Rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#111" />
      <Path d={d} fill="#25F4EE" transform="translate(-.6 -.5)" />
      <Path d={d} fill="#FE2C55" transform="translate(.6 .5)" />
      <Path d={d} fill="#fff" />
    </Svg>
  )
}
