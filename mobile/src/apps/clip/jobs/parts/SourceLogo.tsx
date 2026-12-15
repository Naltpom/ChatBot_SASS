// Logo d'une source de vidéo de Clip Maker : YouTube, Twitch, fichier importé, autre lien.
import Svg, { Path } from 'react-native-svg'
import type { JobOrigin } from '../../../../core/apps/clip/jobs/clip-home.ts'
import { Icon, PlatformLogo } from '../../../../ui/kit'
import { useTheme } from '../../../../ui/theme'

const TWITCH_PURPLE = '#9146FF'
const TWITCH_PATH = 'M4.3 2 3 5.4v14h4.7V22h2.6l2.6-2.6h3.9L22 14.2V2H4.3Zm15.7 11.3-3 3h-4.7l-2.6 2.6v-2.6h-4V3.8H20v9.5ZM17.4 7v5.2h-1.8V7h1.8Zm-4.8 0v5.2h-1.8V7h1.8Z'

export function SourceLogo({ source, size = 20 }: { source: JobOrigin; size?: number }) {
  const { c } = useTheme()
  if (source === 'youtube') return <PlatformLogo platform="youtube" size={size} />
  if (source === 'twitch') return <Svg width={size} height={size} viewBox="0 0 24 24"><Path fill={TWITCH_PURPLE} d={TWITCH_PATH} /></Svg>
  return <Icon name={source === 'file' ? 'upload' : 'link'} size={size} color={c.muted} />
}
