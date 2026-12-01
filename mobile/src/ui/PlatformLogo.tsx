// Logos des plateformes (mêmes dessins que le site), décrits en données dans le registre (lib/platforms.ts, logo).
import type { ComponentType } from 'react'
import Svg, { Circle, Defs, Path, RadialGradient, Rect, Stop } from 'react-native-svg'
import { APP_PLATFORMS, appPlatform, type LogoArt, type Platform } from '../lib/platforms'

const SHAPES = { rect: Rect, circle: Circle, path: Path } as unknown as Record<LogoArt['parts'][number][0], ComponentType<Record<string, unknown>>>

export function PlatformLogo({ platform, size = 16 }: { platform: Platform; size?: number }) {
  // Plateforme inconnue de l'app (serveur plus récent) : dessin TikTok, comme la dernière branche d'avant le registre.
  const art = (appPlatform(platform) ?? APP_PLATFORMS.tiktok).logo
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
