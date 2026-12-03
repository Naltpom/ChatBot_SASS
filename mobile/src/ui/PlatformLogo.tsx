// Logos des plateformes (mêmes dessins que le site), décrits en données dans le registre (lib/platforms.ts, logo).
import type { ComponentType } from 'react'
import Svg, { Circle, Defs, Path, RadialGradient, Rect, Stop } from 'react-native-svg'
import { appPlatform, type LogoArt, type Platform } from '../lib/platforms'

const SHAPES = { rect: Rect, circle: Circle, path: Path } as unknown as Record<LogoArt['parts'][number][0], ComponentType<Record<string, unknown>>>

/** Globe gris : plateforme que cette version de l'app ne connaît pas encore. */
const INCONNUE: LogoArt = {
  parts: [
    ['circle', { cx: '12', cy: '12', r: '10.5', fill: '#8e8e93' }],
    ['path', { d: 'M12 3.5c-2.3 2.4-3.5 5.2-3.5 8.5s1.2 6.1 3.5 8.5M12 3.5c2.3 2.4 3.5 5.2 3.5 8.5s-1.2 6.1-3.5 8.5M4 12h16M5.3 7.5h13.4M5.3 16.5h13.4',
      fill: 'none', stroke: '#fff', strokeWidth: '1.4' }],
  ],
}

export function PlatformLogo({ platform, size = 16 }: { platform: Platform; size?: number }) {
  // Plateforme inconnue de l'app (serveur plus récent que l'app installée) : globe neutre. Avant : le logo TikTok, qui
  // faisait croire qu'une publication Facebook ou Threads était partie sur TikTok (US #4, 01/12/2026).
  const art = appPlatform(platform)?.logo ?? INCONNUE
  const g = art.gradient
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24">
      {g ? (
        <Defs>
          <RadialGradient id={g.id} cx={g.cx} cy={g.cy} r={g.r}>
            {g.stops.map(([offset, color], i) => <Stop key={i} offset={offset} stopColor={color} />)}
          </RadialGradient>
        </Defs>
      ) : null}
      {art.parts.map(([shape, props], i) => { const Shape = SHAPES[shape]; return <Shape key={i} {...props} /> })}
    </Svg>
  )
}
