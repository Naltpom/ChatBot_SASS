// Logo d'une plateforme : le dessin vient du registre du site (platforms.ts → components/platform-parts.tsx).
// Dégradé d'Instagram : un identifiant par logo. Avec un identifiant commun, tous les logos de la page
// renvoient au premier ; s'il est dans un bloc masqué (display: none), le dégradé disparaît partout.
import { useId } from 'react'
import type { Platform } from '../api'
import { PLATFORM_LABEL } from '../api'
import { CM_PLATFORMS, cmPlatform } from '../platforms'

export function PlatformLogo({ platform, size = 16, title }: { platform: Platform; size?: number; title?: boolean }) {
  const gid = `plogo-ig-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const a11y = title ? { role: 'img', 'aria-label': PLATFORM_LABEL[platform] } : { 'aria-hidden': true as const }
  const common = { width: size, height: size, viewBox: '0 0 24 24', className: `plogo plogo-${platform}`, ...a11y }
  // Valeur inconnue venue de l'API : le dessin de TikTok, comme avant le registre.
  return (cmPlatform(platform) ?? CM_PLATFORMS.tiktok).logo(common, gid)
}
