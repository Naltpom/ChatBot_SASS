// Logos des plateformes (versions simplifiées ; Threads : son « @ », Facebook : le « f » dans un rond), dessinés en SVG : lisibles de 12 à 32 px.
// Dégradé d'Instagram : un identifiant par logo. Avec un identifiant commun, tous les logos de la page
// renvoient au premier ; s'il est dans un bloc masqué (display: none), le dégradé disparaît partout.
import { useId } from 'react'
import type { Platform } from '../api'
import { PLATFORM_LABEL } from '../api'

export function PlatformLogo({ platform, size = 16, title }: { platform: Platform; size?: number; title?: boolean }) {
  const gid = `plogo-ig-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const a11y = title ? { role: 'img', 'aria-label': PLATFORM_LABEL[platform] } : { 'aria-hidden': true as const }
  const common = { width: size, height: size, viewBox: '0 0 24 24', className: `plogo plogo-${platform}`, ...a11y }
  if (platform === 'youtube') {
    return (
      <svg {...common}>
        <rect x="1" y="4.5" width="22" height="15" rx="4.5" fill="#FF0033" />
        <path d="M10 8.6v6.8l5.8-3.4z" fill="#fff" />
      </svg>
    )
  }
  if (platform === 'instagram') {
    return (
      <svg {...common}>
        <defs>
          <radialGradient id={gid} cx="30%" cy="107%" r="150%">
            <stop offset="0" stopColor="#FFD776" /><stop offset=".1" stopColor="#FFD776" />
            <stop offset=".5" stopColor="#F3425F" /><stop offset="1" stopColor="#9F31E3" />
          </radialGradient>
        </defs>
        <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill={`url(#${gid})`} />
        <rect x="6" y="6" width="12" height="12" rx="3.6" fill="none" stroke="#fff" strokeWidth="1.8" />
        <circle cx="12" cy="12" r="2.9" fill="none" stroke="#fff" strokeWidth="1.8" />
        <circle cx="15.9" cy="8.1" r="1" fill="#fff" />
      </svg>
    )
  }
  if (platform === 'threads') {
    return (
      <svg {...common}>
        <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#111" />
        <circle cx="12" cy="12" r="2.7" fill="none" stroke="#fff" strokeWidth="1.7" />
        <path d="M14.7 12v1.3a1.9 1.9 0 0 0 3.8 0V12a6.5 6.5 0 1 0-2.6 5.2" fill="none" stroke="#fff" strokeWidth="1.7" strokeLinecap="round" />
      </svg>
    )
  }
  if (platform === 'facebook') {
    return (
      <svg {...common}>
        <circle cx="12" cy="12" r="10.5" fill="#1877F2" />
        <path d="M13.3 22.4v-7.2h2.4l.4-2.8h-2.8v-1.8c0-.8.3-1.4 1.4-1.4h1.5V6.7c-.3 0-1.2-.1-2.2-.1-2.2 0-3.6 1.3-3.6 3.7v2.1H8v2.8h2.4v7.1z" fill="#fff" />
      </svg>
    )
  }
  return (
    <svg {...common}>
      <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#111" />
      <path d="M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z" fill="#25F4EE" transform="translate(-.6 -.5)" />
      <path d="M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z" fill="#FE2C55" transform="translate(.6 .5)" />
      <path d="M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z" fill="#fff" />
    </svg>
  )
}
