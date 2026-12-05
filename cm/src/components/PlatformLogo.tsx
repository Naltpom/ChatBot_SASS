// Logo d'une plateforme : le dessin vient du registre du site (platforms.ts → components/platform-parts.tsx).
// Dégradé d'Instagram : un identifiant par logo. Avec un identifiant commun, tous les logos de la page
// renvoient au premier ; s'il est dans un bloc masqué (display: none), le dégradé disparaît partout.
import { useId } from 'react'
import type { Platform } from '../api'
import { PLATFORM_LABEL } from '../api'
import { cmPlatform } from '../platforms'

export function PlatformLogo({ platform, size = 16, title }: { platform: Platform; size?: number; title?: boolean }) {
  const gid = `plogo-ig-${useId().replaceAll(/[^a-zA-Z0-9_-]/g, '')}`
  const a11y = title ? { role: 'img', 'aria-label': PLATFORM_LABEL[platform] } : { 'aria-hidden': true as const }
  const common = { width: size, height: size, viewBox: '0 0 24 24', className: `plogo plogo-${platform}`, ...a11y }
  // Valeur inconnue venue de l'API : globe neutre (avant : le logo TikTok, trompeur ; US #4).
  const p = cmPlatform(platform)
  if (p) return p.logo(common, gid)
  return (
    <svg {...common}>
      <circle cx="12" cy="12" r="10.5" fill="#8e8e93" />
      <path d="M12 3.5c-2.3 2.4-3.5 5.2-3.5 8.5s1.2 6.1 3.5 8.5M12 3.5c2.3 2.4 3.5 5.2 3.5 8.5s-1.2 6.1-3.5 8.5M4 12h16M5.3 7.5h13.4M5.3 16.5h13.4"
        fill="none" stroke="#fff" strokeWidth="1.4" />
    </svg>
  )
}
